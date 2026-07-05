"""Weekly selection: pick ONE finding per repository, ranked by hiring impact.

Primary path: a single headless ``claude -p`` call returning strict JSON.
Fallback path (claude missing, non-zero exit, malformed JSON, timeout, or
any selection that fails validation): a fixed deterministic priority
order. The strategist never raises out of ``select``.
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from .auditor import Finding
from .claude_client import ClaudeClient, ClaudeUnavailableError
from .config import RepoConfig

# Deterministic fallback priority: earlier rule = higher hiring impact.
RULE_PRIORITY: tuple[str, ...] = (
    "has_changelog",
    "readme_has_screenshot",
    "stale_over_30_days",
    "examples_present",
    "has_tests",
    "test_count_reported",
    "readme_quickstart_present",
    "badges_present",
    "has_roadmap_issue_placeholder",
    "has_ci",
)

_SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}

TARGET_AUDIENCE = (
    "hiring managers screening candidates for AI/automation, Python, R, "
    "growth and marketing-analytics roles"
)


@dataclass(frozen=True)
class Selection:
    """One chosen finding for one repo this week."""

    repo: str
    finding: Finding
    reason: str
    source: str  # "llm" or "fallback"


def _eligible(findings: list[Finding], repo_cfg: RepoConfig) -> list[Finding]:
    return [f for f in findings if f.improvement_type in repo_cfg.allowed_improvement_types]


def _fallback_rank_key(finding: Finding) -> tuple:
    try:
        rule_rank = RULE_PRIORITY.index(finding.rule_id)
    except ValueError:
        rule_rank = len(RULE_PRIORITY)
    return (rule_rank, _SEVERITY_ORDER.get(finding.severity, 3), finding.rule_id)


def fallback_select(
    findings_by_repo: dict[str, list[Finding]],
    repo_configs: dict[str, RepoConfig],
) -> list[Selection]:
    """Deterministic selection: best eligible finding per repo."""
    selections = []
    for repo, findings in sorted(findings_by_repo.items()):
        eligible = _eligible(findings, repo_configs[repo])
        if not eligible:
            continue
        best = min(eligible, key=_fallback_rank_key)
        selections.append(
            Selection(
                repo=repo,
                finding=best,
                reason=f"deterministic priority (rule {best.rule_id}, severity {best.severity})",
                source="fallback",
            )
        )
    return selections


def _build_prompt(
    findings_by_repo: dict[str, list[Finding]],
    repo_configs: dict[str, RepoConfig],
    ledger_history: list[dict],
) -> str:
    payload = {
        repo: {
            "allowed_improvement_types": list(repo_configs[repo].allowed_improvement_types),
            "findings": [f.to_dict() for f in _eligible(findings, repo_configs[repo])],
        }
        for repo, findings in sorted(findings_by_repo.items())
    }
    return (
        "You are the strategist stage of a weekly GitHub portfolio improvement "
        "agent. Your goal is to improve how these public repositories are "
        f"perceived by {TARGET_AUDIENCE}.\n\n"
        "For EACH repository below, pick AT MOST ONE finding to fix this week — "
        "the one with the highest hiring-manager impact. Only choose from the "
        "provided finding IDs; every finding shown is already filtered to the "
        "repo's allowed improvement types.\n\n"
        f"Audit findings by repo:\n{json.dumps(payload, indent=2)}\n\n"
        f"Ledger history (previously applied/declined/skipped):\n"
        f"{json.dumps(ledger_history, indent=2)}\n\n"
        "Respond with ONLY a JSON object, no prose, exactly this shape:\n"
        '{"selections": [{"repo": "<name>", "finding_id": "<8-hex-id>", '
        '"reason": "<one sentence>"}]}\n'
        "Omit a repo entirely if none of its findings are worth doing this week."
    )


def select(
    findings_by_repo: dict[str, list[Finding]],
    repo_configs: dict[str, RepoConfig],
    ledger_history: list[dict],
    claude: ClaudeClient | None,
) -> list[Selection]:
    """Pick one finding per repo. Never raises; always returns a plan."""
    if not any(findings_by_repo.values()):
        return []

    if claude is not None and claude.available():
        try:
            response = claude.run_json(
                _build_prompt(findings_by_repo, repo_configs, ledger_history)
            )
            selections = _validate_llm_selections(response, findings_by_repo, repo_configs)
            if selections is not None:
                return selections
        except ClaudeUnavailableError:
            pass

    return fallback_select(findings_by_repo, repo_configs)


def _validate_llm_selections(
    response: dict,
    findings_by_repo: dict[str, list[Finding]],
    repo_configs: dict[str, RepoConfig],
) -> list[Selection] | None:
    """Strictly validate the LLM plan; None means fall back."""
    raw = response.get("selections")
    if not isinstance(raw, list):
        return None

    by_id = {
        f.id: f
        for repo, findings in findings_by_repo.items()
        for f in _eligible(findings, repo_configs[repo])
    }
    selections: list[Selection] = []
    seen_repos: set[str] = set()
    for item in raw:
        if not isinstance(item, dict):
            return None
        repo = item.get("repo")
        fid = item.get("finding_id")
        finding = by_id.get(fid)
        if finding is None or finding.repo != repo or repo in seen_repos:
            return None
        seen_repos.add(repo)
        selections.append(
            Selection(
                repo=repo,
                finding=finding,
                reason=str(item.get("reason", "selected by model")),
                source="llm",
            )
        )
    return selections
