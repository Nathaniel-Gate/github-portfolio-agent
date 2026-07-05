"""Configuration loading and validation for the portfolio agent.

Reads ``config.yaml`` into typed dataclasses and enforces invariants:
improvement types must be known, and repositories without a test command
may only permit documentation-style improvements (nothing that could
break code can be applied to a repo the agent cannot verify).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml

# Improvement types that never touch executable code. Safe for repos
# that have no test command, because there is nothing to break.
DOCS_ONLY_TYPES = frozenset({"docs", "changelog", "screenshot_instructions"})

# All improvement types the agent understands.
VALID_IMPROVEMENT_TYPES = DOCS_ONLY_TYPES | frozenset({"example", "test", "code_quality"})

DEFAULT_MAX_DIFF_LINES = 400
DEFAULT_MAX_FILES = 10
DEFAULT_MODEL = "claude-sonnet-5"
DEFAULT_CLAUDE_TIMEOUT = 300

DEFAULT_PROTECTED_PATHS = (
    ".env*",
    "data/",
    "*.pem",
    "credentials*",
    ".git/",
)


class ConfigError(Exception):
    """Raised when config.yaml is missing, malformed, or inconsistent."""


@dataclass(frozen=True)
class RepoConfig:
    """A single target repository."""

    name: str
    path: Path
    test_command: str | None
    allowed_improvement_types: tuple[str, ...]

    @property
    def has_tests(self) -> bool:
        return self.test_command is not None


@dataclass(frozen=True)
class AgentConfig:
    """Top-level agent configuration."""

    repos: tuple[RepoConfig, ...]
    max_diff_lines: int = DEFAULT_MAX_DIFF_LINES
    max_files: int = DEFAULT_MAX_FILES
    model: str = DEFAULT_MODEL
    autopush: bool = False
    protected_paths: tuple[str, ...] = DEFAULT_PROTECTED_PATHS
    claude_timeout_seconds: int = DEFAULT_CLAUDE_TIMEOUT

    def repo(self, name: str) -> RepoConfig:
        for repo in self.repos:
            if repo.name == name:
                return repo
        raise ConfigError(f"Unknown repo: {name!r}")


def _parse_repo(raw: dict) -> RepoConfig:
    if not isinstance(raw, dict):
        raise ConfigError(f"Each repo entry must be a mapping, got: {raw!r}")
    try:
        name = raw["name"]
        path = Path(raw["path"]).expanduser()
    except KeyError as exc:
        raise ConfigError(f"Repo entry missing required key {exc} in {raw!r}") from exc

    test_command = raw.get("test_command")
    if test_command is not None and not isinstance(test_command, str):
        raise ConfigError(f"{name}: test_command must be a string or null")

    types = tuple(raw.get("allowed_improvement_types") or sorted(DOCS_ONLY_TYPES))
    unknown = set(types) - VALID_IMPROVEMENT_TYPES
    if unknown:
        raise ConfigError(f"{name}: unknown improvement types: {sorted(unknown)}")

    if test_command is None:
        non_docs = set(types) - DOCS_ONLY_TYPES
        if non_docs:
            raise ConfigError(
                f"{name}: has no test_command, so only docs-type improvements are "
                f"allowed (offending types: {sorted(non_docs)}). Code cannot be "
                "changed in a repo the agent cannot verify."
            )

    return RepoConfig(
        name=name,
        path=path,
        test_command=test_command,
        allowed_improvement_types=types,
    )


def load_config(path: Path | str) -> AgentConfig:
    """Load and validate config.yaml.

    Raises ConfigError on any structural problem, including a repo path
    that does not exist on disk.
    """
    path = Path(path)
    if not path.exists():
        raise ConfigError(f"Config file not found: {path}")

    with open(path, encoding="utf-8") as fh:
        raw = yaml.safe_load(fh) or {}
    if not isinstance(raw, dict):
        raise ConfigError("config.yaml must be a mapping at the top level")

    repos_raw = raw.get("repos")
    if not repos_raw:
        raise ConfigError("config.yaml must define a non-empty 'repos' list")

    repos = tuple(_parse_repo(entry) for entry in repos_raw)
    names = [r.name for r in repos]
    if len(names) != len(set(names)):
        raise ConfigError("Duplicate repo names in config.yaml")
    for repo in repos:
        if not repo.path.is_dir():
            raise ConfigError(f"{repo.name}: path does not exist: {repo.path}")

    caps = raw.get("caps") or {}
    protected = raw.get("protected_paths")

    return AgentConfig(
        repos=repos,
        max_diff_lines=int(caps.get("max_diff_lines", DEFAULT_MAX_DIFF_LINES)),
        max_files=int(caps.get("max_files", DEFAULT_MAX_FILES)),
        model=str(raw.get("model", DEFAULT_MODEL)),
        autopush=bool(raw.get("autopush", False)),
        protected_paths=tuple(protected) if protected else DEFAULT_PROTECTED_PATHS,
        claude_timeout_seconds=int(raw.get("claude_timeout_seconds", DEFAULT_CLAUDE_TIMEOUT)),
    )
