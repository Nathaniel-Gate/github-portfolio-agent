"""Hard safety gates. Every applied change must pass all of them.

Gates:
  1. Baseline tests green BEFORE any change (red baseline = skip repo).
  2. Tests green AFTER the change.
  3. Secret / personal-data scan over the staged diff (generic credential
     shapes shipped in-code, plus operator-specific patterns loaded from the
     gitignored state/private_patterns.txt).
  4. Diff size caps (changed lines, changed files).
  5. Protected path check (.env*, data/, *.pem, credentials*, .git/, ...).
  6. Empty diff = no commit.
  7. Commit message must reference a finding ID.

Any failure reverts the target working tree to its pre-run state.
"""

from __future__ import annotations

import fnmatch
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

# Generic credential / PII shapes that must never appear in a committed diff.
# These ship with the repo. Owner-specific identifiers (names, client names,
# personal phone numbers, private path fragments) do NOT live here — they are
# loaded at runtime from the gitignored state/private_patterns.txt (see
# load_private_patterns and examples/private_patterns.example.txt).
_GENERIC_PATTERNS: tuple[tuple[str, str], ...] = (
    ("anthropic_key", r"sk-ant-"),
    ("github_token", r"ghp_[A-Za-z0-9]"),
    ("github_pat", r"github_pat_"),
    ("aws_key", r"AKIA[0-9A-Z]{16}"),
    ("private_key", r"BEGIN .* PRIVATE KEY"),
    ("google_sheet", r"docs\.google\.com/spreadsheets"),
    ("email_address", r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+\.[A-Za-z0-9.-]*[A-Za-z]{2}"),
    # Heuristic phone shapes: a bare 10-15 digit run, or classic separated
    # groups (e.g. "+44 7700 900123", "020 7946 0958", "555-867-5309").
    (
        "phone_number",
        r"(?<![\w.-])\+?(?:\d{10,15}|\(?\d{1,4}\)?[ .-]\d{3,4}[ .-]\d{3,6})(?![\w.-])",
    ),
)

GENERIC_SECRET_PATTERNS: tuple[tuple[str, re.Pattern], ...] = tuple(
    (name, re.compile(pattern)) for name, pattern in _GENERIC_PATTERNS
)

# Default location of the private (never-committed) pattern file. state/ is
# gitignored, so these identifiers exist only on the operator's machine.
PRIVATE_PATTERNS_FILE = Path(__file__).resolve().parents[2] / "state" / "private_patterns.txt"


def load_private_patterns(path: Path | None = None) -> tuple[tuple[str, re.Pattern], ...]:
    """Load extra secret-scan regexes from a private pattern file.

    Format: one regex per line; blank lines and lines starting with ``#`` are
    ignored. Patterns are compiled case-insensitively (broader matching is
    safer for a blocklist). A missing file yields no extra patterns; an
    invalid regex raises ValueError so a broken blocklist fails loudly.

    Matches are reported as ``private_line<N>`` (the line number), so gate
    output never echoes the private pattern text itself.
    """
    if path is None:
        path = PRIVATE_PATTERNS_FILE
    if not path.exists():
        return ()
    patterns: list[tuple[str, re.Pattern]] = []
    for lineno, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        try:
            patterns.append((f"private_line{lineno}", re.compile(line, re.IGNORECASE)))
        except re.error as exc:
            raise ValueError(f"{path}:{lineno}: invalid regex {line!r}: {exc}") from exc
    return tuple(patterns)

FINDING_REF_RE = re.compile(r"\[finding ([0-9a-f]{8})\]")


@dataclass(frozen=True)
class GateResult:
    """Outcome of one gate."""

    gate: str
    passed: bool
    detail: str = ""

    def __bool__(self) -> bool:
        return self.passed


def scan_for_secrets(
    text: str, private_patterns: tuple[tuple[str, re.Pattern], ...] | None = None
) -> GateResult:
    """Gate 3: fail if any secret / personal-data pattern matches.

    Scans against the shipped GENERIC_SECRET_PATTERNS plus the operator's
    private patterns (loaded from state/private_patterns.txt when
    ``private_patterns`` is None; pass an explicit tuple to override).
    """
    if private_patterns is None:
        private_patterns = load_private_patterns()
    all_patterns = GENERIC_SECRET_PATTERNS + tuple(private_patterns)
    hits = sorted({name for name, pattern in all_patterns if pattern.search(text)})
    if hits:
        return GateResult("secret_scan", False, f"matched patterns: {', '.join(hits)}")
    return GateResult("secret_scan", True)


def count_diff_lines(diff_text: str) -> int:
    """Count added plus removed lines in a unified diff."""
    count = 0
    for line in diff_text.splitlines():
        if line.startswith("+++") or line.startswith("---"):
            continue
        if line.startswith("+") or line.startswith("-"):
            count += 1
    return count


def check_diff_caps(
    diff_text: str, changed_files: list[str], max_diff_lines: int, max_files: int
) -> GateResult:
    """Gate 4: reject oversized changes."""
    lines = count_diff_lines(diff_text)
    if lines > max_diff_lines:
        return GateResult(
            "diff_caps", False, f"{lines} changed lines exceeds cap of {max_diff_lines}"
        )
    if len(changed_files) > max_files:
        return GateResult(
            "diff_caps", False, f"{len(changed_files)} files exceeds cap of {max_files}"
        )
    return GateResult("diff_caps", True)


def _path_matches(path: str, pattern: str) -> bool:
    path = path.strip("/")
    pattern = pattern.strip()
    if pattern.endswith("/"):
        # Directory pattern: match a directory of that name at any depth.
        prefix = pattern.rstrip("/")
        return any(fnmatch.fnmatch(part, prefix) for part in path.split("/")[:-1])
    return fnmatch.fnmatch(path, pattern) or fnmatch.fnmatch(Path(path).name, pattern)


def check_protected_paths(changed_files: list[str], protected: tuple[str, ...]) -> GateResult:
    """Gate 5: no change may touch a protected path."""
    violations = [
        f for f in changed_files if any(_path_matches(f, pat) for pat in protected)
    ]
    if violations:
        return GateResult(
            "protected_paths", False, f"protected paths touched: {', '.join(violations)}"
        )
    return GateResult("protected_paths", True)


def check_nonempty_diff(diff_text: str) -> GateResult:
    """Gate 6: an empty diff is never committed."""
    if not diff_text.strip():
        return GateResult("nonempty_diff", False, "diff is empty; nothing to commit")
    return GateResult("nonempty_diff", True)


def check_finding_reference(commit_message: str) -> GateResult:
    """Gate 7: commit message must cite the finding it addresses."""
    if not FINDING_REF_RE.search(commit_message):
        return GateResult(
            "finding_reference",
            False,
            "commit message does not reference a finding ID ([finding xxxxxxxx])",
        )
    return GateResult("finding_reference", True)


def run_tests(repo_path: Path, test_command: str | None, timeout: int = 900) -> GateResult:
    """Gates 1 and 2: run the repo's own test command.

    A repo with no test command passes vacuously (config restricts such
    repos to docs-only improvements).
    """
    if test_command is None:
        return GateResult("tests", True, "no test command configured (docs-only repo)")
    try:
        proc = subprocess.run(
            test_command,
            shell=True,
            cwd=repo_path,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return GateResult("tests", False, f"test command failed to run: {exc}")
    if proc.returncode != 0:
        tail = (proc.stdout + "\n" + proc.stderr).strip()[-800:]
        return GateResult("tests", False, f"exit {proc.returncode}: {tail}")
    return GateResult("tests", True)


def run_all_diff_gates(
    diff_text: str,
    changed_files: list[str],
    protected: tuple[str, ...],
    max_diff_lines: int,
    max_files: int,
    private_patterns: tuple[tuple[str, re.Pattern], ...] | None = None,
) -> list[GateResult]:
    """Run every diff-level gate; returns all results (some may have failed)."""
    return [
        check_nonempty_diff(diff_text),
        check_protected_paths(changed_files, protected),
        scan_for_secrets(diff_text, private_patterns=private_patterns),
        check_diff_caps(diff_text, changed_files, max_diff_lines, max_files),
    ]
