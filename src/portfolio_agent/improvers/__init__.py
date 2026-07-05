"""Improvers: turn one audit finding into concrete file edits.

Each improver edits files inside the target repository working tree and
returns an ``ImproveResult``. Committing (and reverting on gate failure)
is the orchestrator's job, never the improver's.

Dispatch by improvement type:
  docs / changelog / screenshot_instructions / example -> docs.apply
  code_quality                                          -> code_quality.apply
  test                                                  -> tests_improver.apply
"""

from __future__ import annotations

from dataclasses import dataclass

HARD_RULES = (
    "Hard rules:\n"
    "- Make the MINIMAL diff that resolves the finding; nothing unrelated.\n"
    "- Do not add any new dependencies.\n"
    "- Do not include any personal data, credentials, phone numbers, email\n"
    "  addresses, client names, or links to private documents.\n"
    "- Never touch these protected paths: {protected}.\n"
    "- Do not rewrite git history and do not run any git commands.\n"
    "- Plain professional English; no emoji."
)


@dataclass(frozen=True)
class ImproveResult:
    """Outcome of one improvement attempt (before gating)."""

    changed: bool
    used_llm: bool
    notes: str = ""
