"""Deterministic repository inventory.

Everything here is read-only: file listings, README inspection, and
read-only git queries (status, log, rev-list). A dirty working tree is
reported so the orchestrator can skip the repo entirely.
"""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from .config import RepoConfig

EXCLUDED_DIRS = {
    ".git",
    "node_modules",
    "venv",
    ".venv",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".Rproj.user",
    ".idea",
    ".vscode",
}

CODE_EXTENSIONS = {".py", ".r", ".js", ".ts", ".jsx", ".tsx", ".mjs", ".cjs", ".sh"}
IMAGE_REF_RE = re.compile(
    r"!\[[^\]]*\]\([^)]+\.(?:png|jpe?g|gif|svg|webp)[^)]*\)|<img\s", re.IGNORECASE
)


@dataclass
class RepoInventory:
    """Everything the auditor needs to know about one repository."""

    name: str
    path: Path
    files: list[str] = field(default_factory=list)
    readme_path: str | None = None
    readme_text: str = ""
    readme_lines: int = 0
    has_tests: bool = False
    has_changelog: bool = False
    has_ci: bool = False
    has_examples: bool = False
    has_images: bool = False
    has_code: bool = False
    is_git: bool = False
    dirty: bool = False
    last_commit_date: datetime | None = None
    days_since_commit: int | None = None
    unpushed_commits: int | None = None

    @property
    def file_count(self) -> int:
        return len(self.files)


def _run_git(path: Path, *args: str) -> str | None:
    """Run a read-only git command; return stdout or None on failure."""
    try:
        result = subprocess.run(
            ["git", *args],
            cwd=path,
            capture_output=True,
            text=True,
            timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0:
        return None
    return result.stdout


def list_files(path: Path) -> list[str]:
    """Recursively list files relative to *path*, skipping vendored dirs."""
    files: list[str] = []
    for entry in sorted(path.rglob("*")):
        if not entry.is_file():
            continue
        rel = entry.relative_to(path)
        if any(part in EXCLUDED_DIRS for part in rel.parts):
            continue
        files.append(rel.as_posix())
    return files


def _dir_has_files(path: Path, name: str) -> bool:
    sub = path / name
    return sub.is_dir() and any(p.is_file() for p in sub.rglob("*"))


def scan_repo(repo: RepoConfig, now: datetime | None = None) -> RepoInventory:
    """Build a read-only inventory of one repository."""
    now = now or datetime.now(timezone.utc)
    inv = RepoInventory(name=repo.name, path=repo.path)
    inv.files = list_files(repo.path)

    for candidate in ("README.md", "README.rst", "README"):
        readme = repo.path / candidate
        if readme.is_file():
            inv.readme_path = candidate
            inv.readme_text = readme.read_text(encoding="utf-8", errors="replace")
            inv.readme_lines = inv.readme_text.count("\n") + 1
            break

    lower_files = [f.lower() for f in inv.files]
    inv.has_changelog = any(
        f in ("changelog.md", "changelog", "changelog.rst") for f in lower_files
    )
    inv.has_tests = _dir_has_files(repo.path, "tests") or any(
        re.search(r"(^|/)(test_[^/]+|[^/]+[._]test)\.(py|r|js|ts|mjs)$", f)
        for f in lower_files
    )
    inv.has_ci = any(f.startswith(".github/workflows/") for f in inv.files)
    inv.has_examples = _dir_has_files(repo.path, "examples")
    inv.has_images = bool(IMAGE_REF_RE.search(inv.readme_text))
    inv.has_code = any(Path(f).suffix.lower() in CODE_EXTENSIONS for f in inv.files)

    inv.is_git = (repo.path / ".git").exists()
    if inv.is_git:
        status = _run_git(repo.path, "status", "--porcelain")
        inv.dirty = bool(status.strip()) if status is not None else True

        stamp = _run_git(repo.path, "log", "-1", "--format=%ct")
        if stamp and stamp.strip().isdigit():
            inv.last_commit_date = datetime.fromtimestamp(int(stamp.strip()), tz=timezone.utc)
            inv.days_since_commit = max(0, (now - inv.last_commit_date).days)

        counted = _run_git(repo.path, "rev-list", "--count", "@{upstream}..HEAD")
        if counted is not None and counted.strip().isdigit():
            inv.unpushed_commits = int(counted.strip())

    return inv
