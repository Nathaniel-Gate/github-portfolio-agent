"""Code-quality improver. LLM-only: code is never generated from templates.

If the claude CLI is unavailable the improvement is skipped outright —
a deterministic fallback that edits code without judgment would violate
the "real improvement only" principle and risk breaking working repos.
"""

from __future__ import annotations

from ..auditor import Finding
from ..claude_client import ClaudeClient, ClaudeUnavailableError
from ..config import RepoConfig
from ..scanner import RepoInventory
from . import HARD_RULES, ImproveResult

_SKIP_NOTE = (
    "skipped: code_quality improvements are LLM-only (code is never "
    "templated) and the claude CLI is unavailable"
)


def apply(
    finding: Finding,
    inventory: RepoInventory,
    repo_cfg: RepoConfig,
    claude: ClaudeClient | None,
    open_findings: list[Finding],
    protected_paths: tuple[str, ...],
) -> ImproveResult:
    """Apply one small code-quality improvement, or skip without an LLM."""
    if claude is None or not claude.available():
        return ImproveResult(changed=False, used_llm=False, notes=_SKIP_NOTE)

    file_list = "\n".join(inventory.files[:200])
    prompt = (
        f"You are making ONE small, safe code-quality improvement to the repo "
        f"'{repo_cfg.name}' (current directory).\n\n"
        f"Finding {finding.id} ({finding.rule_id}, severity {finding.severity}): "
        f"{finding.description}\n"
        f"Why it matters to hiring managers: {finding.hiring_impact}\n\n"
        "Task: resolve the finding with the smallest possible behaviour-"
        "preserving change. The repo's test suite will be run afterwards and "
        "must still pass. If nothing safe can be done, change nothing.\n\n"
        f"Files in the repo:\n{file_list}\n\n"
        + HARD_RULES.format(protected=", ".join(protected_paths))
    )
    try:
        claude.run(prompt, cwd=str(repo_cfg.path), permission_mode="acceptEdits")
    except ClaudeUnavailableError:
        return ImproveResult(changed=False, used_llm=False, notes=_SKIP_NOTE)
    return ImproveResult(changed=True, used_llm=True, notes="LLM edit completed")
