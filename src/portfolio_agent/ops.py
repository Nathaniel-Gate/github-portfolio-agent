"""Git and GitHub operations for target repositories.

All git access is via subprocess; GitHub access is via the ``gh`` CLI.
Commits are only ever local (``--apply`` never pushes); pushing is an
explicit separate step. One rolling "Portfolio roadmap" issue is
maintained per repo, updated in place — never duplicated.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from .gates import check_finding_reference

AGENT_TRAILER = "Co-Authored-By: Claude <noreply@anthropic.com>"
ROADMAP_ISSUE_TITLE = "Portfolio roadmap"


class OpsError(Exception):
    """Raised when a git/gh operation fails or is refused."""


def _git(repo: Path, *args: str, check: bool = True) -> str:
    result = subprocess.run(
        ["git", *args], cwd=repo, capture_output=True, text=True, timeout=120
    )
    if check and result.returncode != 0:
        raise OpsError(f"git {' '.join(args)} failed: {result.stderr.strip()[:500]}")
    return result.stdout


def working_tree_clean(repo: Path) -> bool:
    return not _git(repo, "status", "--porcelain").strip()


def untracked_files(repo: Path) -> set[str]:
    out = _git(repo, "status", "--porcelain")
    return {
        line[3:].strip().strip('"')
        for line in out.splitlines()
        if line.startswith("?? ")
    }


def stage_all(repo: Path) -> None:
    _git(repo, "add", "-A")


def staged_diff(repo: Path) -> str:
    return _git(repo, "diff", "--cached")


def staged_files(repo: Path) -> list[str]:
    out = _git(repo, "diff", "--cached", "--name-only")
    return [line.strip() for line in out.splitlines() if line.strip()]


def revert_working_tree(repo: Path, pre_untracked: set[str]) -> None:
    """Restore the repo exactly to its pre-run state.

    Unstages everything, reverts tracked-file modifications, and removes
    only untracked files that did not exist before this run.
    """
    _git(repo, "reset", "--quiet", check=False)
    _git(repo, "checkout", "--", ".", check=False)
    for rel in sorted(untracked_files(repo) - pre_untracked, reverse=True):
        target = repo / rel
        if target.is_file():
            target.unlink()
        elif target.is_dir():
            shutil.rmtree(target)


def compose_commit_message(kind: str, summary: str, finding_id: str) -> str:
    """Conventional commit message with finding reference and AI trailer."""
    return f"{kind}: {summary} [finding {finding_id}]\n\n{AGENT_TRAILER}"


def commit(repo: Path, message: str) -> str:
    """Commit staged changes. Refuses messages without a finding reference
    or the transparency trailer. Returns the new commit SHA."""
    if not check_finding_reference(message):
        raise OpsError("refusing to commit: message has no finding ID reference")
    if AGENT_TRAILER not in message:
        raise OpsError("refusing to commit: message is missing the AI transparency trailer")
    _git(repo, "commit", "-m", message, "--quiet")
    return _git(repo, "rev-parse", "HEAD").strip()


@dataclass(frozen=True)
class UnpushedCommit:
    sha: str
    subject: str
    is_agent: bool


def unpushed_commits(repo: Path) -> list[UnpushedCommit] | None:
    """Commits ahead of upstream; None if no upstream is configured."""
    probe = subprocess.run(
        ["git", "rev-parse", "--abbrev-ref", "@{upstream}"],
        cwd=repo,
        capture_output=True,
        text=True,
    )
    if probe.returncode != 0:
        return None
    out = _git(repo, "log", "@{upstream}..HEAD", "--format=%H%x1f%s%x1f%b%x1e")
    commits = []
    for record in out.split("\x1e"):
        record = record.strip()
        if not record:
            continue
        sha, subject, body = (record.split("\x1f") + ["", ""])[:3]
        commits.append(
            UnpushedCommit(sha=sha, subject=subject, is_agent=AGENT_TRAILER in body)
        )
    return commits


def push(repo: Path) -> None:
    _git(repo, "push")


# -- GitHub roadmap issue (via gh) --------------------------------------


def gh_available() -> bool:
    return shutil.which("gh") is not None


def _gh(repo: Path, *args: str) -> str:
    result = subprocess.run(
        ["gh", *args], cwd=repo, capture_output=True, text=True, timeout=60
    )
    if result.returncode != 0:
        raise OpsError(f"gh {' '.join(args[:2])} failed: {result.stderr.strip()[:500]}")
    return result.stdout


def build_roadmap_body(open_findings: list[dict], applied: list[dict]) -> str:
    """Render the rolling roadmap issue body (Renovate-dashboard style)."""
    lines = [
        "This issue is maintained automatically by",
        "[github-portfolio-agent](https://github.com/Nathaniel-Gate/github-portfolio-agent).",
        "It lists open improvement findings from the weekly audit. Edits to the",
        "body will be overwritten on the next sync.",
        "",
        "## Open findings",
        "",
    ]
    if open_findings:
        for f in open_findings:
            lines.append(
                f"- [ ] `{f['id']}` {f.get('description', f.get('rule_id', ''))}"
            )
    else:
        lines.append("_No open findings — the audit is clean._")
    if applied:
        lines += ["", "## Recently applied", ""]
        for f in applied:
            sha = (f.get("commit_sha") or "")[:7]
            lines.append(
                f"- [x] `{f['id']}` {f.get('description', f.get('rule_id', ''))}"
                + (f" ({sha})" if sha else "")
            )
    return "\n".join(lines) + "\n"


def sync_roadmap_issue(repo: Path, body: str) -> str:
    """Create or update (never duplicate) the rolling roadmap issue.

    Returns 'created', 'updated', or raises OpsError.
    """
    import json as _json

    out = _gh(
        repo,
        "issue",
        "list",
        "--state",
        "open",
        "--search",
        f'"{ROADMAP_ISSUE_TITLE}" in:title',
        "--json",
        "number,title",
    )
    issues = _json.loads(out or "[]")
    existing = [i for i in issues if i.get("title") == ROADMAP_ISSUE_TITLE]
    if existing:
        number = str(existing[0]["number"])
        _gh(repo, "issue", "edit", number, "--body", body)
        return "updated"
    _gh(repo, "issue", "create", "--title", ROADMAP_ISSUE_TITLE, "--body", body)
    return "created"
