"""Rule-based repository audit.

Rules are declared in ``rules.yaml`` (severity, improvement type, hiring
rationale); the boolean checks themselves are implemented here against a
``RepoInventory``. A rule that is NOT satisfied produces a Finding with a
stable ID derived from ``repo:rule`` so the same gap always maps to the
same ID across runs (which lets declines stick forever).
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Callable

import yaml

from .scanner import RepoInventory

STALE_DAYS = 30

_QUICKSTART_RE = re.compile(
    r"^#{1,4}\s*.*(quick\s*start|getting\s+started|installation|install\b|usage|setup)",
    re.IGNORECASE | re.MULTILINE,
)
_TEST_COUNT_RE = re.compile(
    r"\b\d+\s+(?:tests?\s+)?passing\b|\btests-\d+|\b\d+\s+tests\b", re.IGNORECASE
)
_BADGE_RE = re.compile(r"img\.shields\.io|badge\.svg|!\[[^\]]*badge", re.IGNORECASE)
_ROADMAP_RE = re.compile(r"^#{1,4}\s*.*roadmap|\broadmap\b.*issues?/\d+", re.IGNORECASE | re.MULTILINE)


class RulesError(Exception):
    """Raised when rules.yaml is missing or malformed."""


@dataclass(frozen=True)
class Rule:
    """One audit rule, as declared in rules.yaml."""

    id: str
    description: str
    severity: str
    improvement_type: str
    hiring_impact: str
    requires_code: bool = False


@dataclass(frozen=True)
class Finding:
    """A rule violation for a specific repository."""

    id: str
    repo: str
    rule_id: str
    severity: str
    improvement_type: str
    description: str
    hiring_impact: str

    def to_dict(self) -> dict:
        return asdict(self)


def finding_id(repo: str, rule_id: str) -> str:
    """Stable 8-hex-char ID for a (repo, rule) pair."""
    return hashlib.sha1(f"{repo}:{rule_id}".encode("utf-8")).hexdigest()[:8]


# Each check returns True when the rule is SATISFIED (no finding).
CHECKS: dict[str, Callable[[RepoInventory], bool]] = {
    "readme_has_screenshot": lambda inv: inv.has_images,
    "has_changelog": lambda inv: inv.has_changelog,
    "has_roadmap_issue_placeholder": lambda inv: bool(_ROADMAP_RE.search(inv.readme_text)),
    "readme_quickstart_present": lambda inv: bool(_QUICKSTART_RE.search(inv.readme_text)),
    "test_count_reported": lambda inv: bool(_TEST_COUNT_RE.search(inv.readme_text)),
    "stale_over_30_days": lambda inv: (
        inv.days_since_commit is None or inv.days_since_commit <= STALE_DAYS
    ),
    "examples_present": lambda inv: inv.has_examples,
    "badges_present": lambda inv: bool(_BADGE_RE.search(inv.readme_text)),
    "has_tests": lambda inv: inv.has_tests,
    "has_ci": lambda inv: inv.has_ci,
}


def load_rules(path: Path | str) -> list[Rule]:
    """Load rule declarations from rules.yaml."""
    path = Path(path)
    if not path.exists():
        raise RulesError(f"Rules file not found: {path}")
    with open(path, encoding="utf-8") as fh:
        raw = yaml.safe_load(fh) or {}
    entries = raw.get("rules")
    if not entries:
        raise RulesError("rules.yaml must define a non-empty 'rules' list")

    rules = []
    for entry in entries:
        rule = Rule(
            id=entry["id"],
            description=entry.get("description", entry["id"]),
            severity=entry.get("severity", "medium"),
            improvement_type=entry.get("improvement_type", "docs"),
            hiring_impact=str(entry.get("hiring_impact", "")).strip(),
            requires_code=bool(entry.get("requires_code", False)),
        )
        if rule.id not in CHECKS:
            raise RulesError(f"rules.yaml references unknown check: {rule.id}")
        rules.append(rule)
    return rules


def audit(inventory: RepoInventory, rules: list[Rule]) -> list[Finding]:
    """Run every applicable rule against one repo inventory."""
    findings: list[Finding] = []
    for rule in rules:
        if rule.requires_code and not inventory.has_code:
            continue
        satisfied = CHECKS[rule.id](inventory)
        if satisfied:
            continue
        findings.append(
            Finding(
                id=finding_id(inventory.name, rule.id),
                repo=inventory.name,
                rule_id=rule.id,
                severity=rule.severity,
                improvement_type=rule.improvement_type,
                description=rule.description,
                hiring_impact=rule.hiring_impact,
            )
        )
    return findings
