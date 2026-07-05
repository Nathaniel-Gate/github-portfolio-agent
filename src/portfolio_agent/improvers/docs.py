"""Docs-family improver: docs, changelog, screenshot_instructions, example.

Primary path: a tightly scoped ``claude -p`` run with cwd set to the
target repo and ``--permission-mode acceptEdits``. Deterministic
fallbacks exist for the changelog type (CHANGELOG.md seeded from git
history) and the docs type (a Roadmap section appended to the README
from open findings). The creative types (screenshot_instructions,
example) are skipped when the LLM is unavailable rather than templated.
"""

from __future__ import annotations

import subprocess
from collections import OrderedDict
from pathlib import Path

from ..auditor import Finding
from ..claude_client import ClaudeClient, ClaudeUnavailableError
from ..config import RepoConfig
from ..scanner import RepoInventory
from . import HARD_RULES, ImproveResult

_LLM_TASKS = {
    "docs": (
        "Improve the README to resolve the finding. Keep the author's voice "
        "and structure; change only what the finding requires."
    ),
    "changelog": (
        "Create or update CHANGELOG.md in Keep-a-Changelog style, derived "
        "only from the repository's actual git history (git log). Do not "
        "invent entries."
    ),
    "screenshot_instructions": (
        "Add a short section to the README describing what screenshots or "
        "demo output would best showcase this project, with exact commands "
        "to reproduce them. Do not fabricate images or link to files that "
        "do not exist."
    ),
    "example": (
        "Add one minimal, runnable example under examples/ that demonstrates "
        "the project's core value, plus a one-line README pointer to it. Use "
        "only existing project code and stdlib."
    ),
}


def apply(
    finding: Finding,
    inventory: RepoInventory,
    repo_cfg: RepoConfig,
    claude: ClaudeClient | None,
    open_findings: list[Finding],
    protected_paths: tuple[str, ...],
) -> ImproveResult:
    """Apply a docs-family improvement for *finding* inside the repo."""
    if claude is not None and claude.available():
        try:
            return _apply_with_llm(finding, inventory, repo_cfg, claude, protected_paths)
        except ClaudeUnavailableError:
            pass

    if finding.improvement_type == "changelog":
        return _fallback_changelog(repo_cfg.path)
    if finding.improvement_type == "docs":
        return _fallback_roadmap_section(inventory, open_findings)
    return ImproveResult(
        changed=False,
        used_llm=False,
        notes=(
            f"skipped: {finding.improvement_type} improvements are LLM-only "
            "(no templated fallback) and the claude CLI is unavailable"
        ),
    )


def _apply_with_llm(
    finding: Finding,
    inventory: RepoInventory,
    repo_cfg: RepoConfig,
    claude: ClaudeClient,
    protected_paths: tuple[str, ...],
) -> ImproveResult:
    task = _LLM_TASKS[finding.improvement_type]
    file_list = "\n".join(inventory.files[:200])
    prompt = (
        f"You are making ONE small documentation improvement to the repo "
        f"'{repo_cfg.name}' (current directory).\n\n"
        f"Finding {finding.id} ({finding.rule_id}, severity {finding.severity}): "
        f"{finding.description}\n"
        f"Why it matters to hiring managers: {finding.hiring_impact}\n\n"
        f"Task: {task}\n\n"
        f"Files in the repo:\n{file_list}\n\n"
        + HARD_RULES.format(protected=", ".join(protected_paths))
    )
    claude.run(prompt, cwd=str(repo_cfg.path), permission_mode="acceptEdits")
    return ImproveResult(changed=True, used_llm=True, notes="LLM edit completed")


def _fallback_changelog(repo_path: Path) -> ImproveResult:
    """Deterministic CHANGELOG.md seeded from git log, grouped by date."""
    changelog = repo_path / "CHANGELOG.md"
    if changelog.exists():
        return ImproveResult(changed=False, used_llm=False, notes="CHANGELOG.md already exists")

    result = subprocess.run(
        ["git", "log", "--reverse", "--date=short", "--format=%ad%x1f%s"],
        cwd=repo_path,
        capture_output=True,
        text=True,
        timeout=60,
    )
    if result.returncode != 0 or not result.stdout.strip():
        return ImproveResult(changed=False, used_llm=False, notes="git log unavailable")

    by_date: OrderedDict[str, list[str]] = OrderedDict()
    for line in result.stdout.strip().splitlines():
        date, _, subject = line.partition("\x1f")
        by_date.setdefault(date.strip(), []).append(subject.strip())

    lines = [
        "# Changelog",
        "",
        "All notable changes to this project are documented here.",
        "Generated from the project's git history.",
        "",
    ]
    for date in reversed(by_date):
        lines.append(f"## {date}")
        lines.append("")
        lines.extend(f"- {subject}" for subject in by_date[date])
        lines.append("")
    changelog.write_text("\n".join(lines), encoding="utf-8")
    return ImproveResult(
        changed=True, used_llm=False, notes="created CHANGELOG.md from git history"
    )


def _fallback_roadmap_section(
    inventory: RepoInventory, open_findings: list[Finding]
) -> ImproveResult:
    """Append a Roadmap section to the README built from open findings."""
    if inventory.readme_path is None:
        return ImproveResult(changed=False, used_llm=False, notes="no README to extend")
    readme = inventory.path / inventory.readme_path
    text = readme.read_text(encoding="utf-8")
    if "## Roadmap" in text:
        return ImproveResult(changed=False, used_llm=False, notes="README already has a Roadmap")

    items = [f for f in open_findings if f.repo == inventory.name][:6]
    if not items:
        return ImproveResult(changed=False, used_llm=False, notes="no open findings to list")

    lines = ["", "## Roadmap", ""]
    lines.extend(f"- {f.description}" for f in items)
    lines.append("")
    readme.write_text(text.rstrip("\n") + "\n" + "\n".join(lines), encoding="utf-8")
    return ImproveResult(
        changed=True, used_llm=False, notes="appended Roadmap section to README"
    )
