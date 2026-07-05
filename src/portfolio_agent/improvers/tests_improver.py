"""Test-gap improver. LLM-only: test code is never generated from templates.

If the claude CLI is unavailable the improvement is skipped outright.
Templated tests would be vanity coverage — the opposite of the agent's
"real improvement only" principle.
"""

from __future__ import annotations

from ..auditor import Finding
from ..claude_client import ClaudeClient, ClaudeUnavailableError
from ..config import RepoConfig
from ..scanner import RepoInventory
from . import HARD_RULES, ImproveResult

_SKIP_NOTE = (
    "skipped: test improvements are LLM-only (tests are never templated) "
    "and the claude CLI is unavailable"
)


def apply(
    finding: Finding,
    inventory: RepoInventory,
    repo_cfg: RepoConfig,
    claude: ClaudeClient | None,
    open_findings: list[Finding],
    protected_paths: tuple[str, ...],
) -> ImproveResult:
    """Add a small number of meaningful tests, or skip without an LLM."""
    if claude is None or not claude.available():
        return ImproveResult(changed=False, used_llm=False, notes=_SKIP_NOTE)

    file_list = "\n".join(inventory.files[:200])
    prompt = (
        f"You are adding a SMALL number of meaningful tests to the repo "
        f"'{repo_cfg.name}' (current directory).\n\n"
        f"Finding {finding.id} ({finding.rule_id}, severity {finding.severity}): "
        f"{finding.description}\n"
        f"Why it matters to hiring managers: {finding.hiring_impact}\n\n"
        "Task: add at most a handful of tests that verify real behaviour of "
        "existing code (edge cases, error paths). Follow the repo's existing "
        f"test conventions. The suite is run with: {repo_cfg.test_command}\n"
        "Every test you add must pass. Do not modify non-test code.\n\n"
        f"Files in the repo:\n{file_list}\n\n"
        + HARD_RULES.format(protected=", ".join(protected_paths))
    )
    try:
        claude.run(prompt, cwd=str(repo_cfg.path), permission_mode="acceptEdits")
    except ClaudeUnavailableError:
        return ImproveResult(changed=False, used_llm=False, notes=_SKIP_NOTE)
    return ImproveResult(changed=True, used_llm=True, notes="LLM edit completed")
