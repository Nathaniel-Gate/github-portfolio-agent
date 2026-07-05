"""Shared fixtures for the portfolio agent test suite."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from portfolio_agent.auditor import Finding, finding_id  # noqa: E402
from portfolio_agent.config import RepoConfig  # noqa: E402


@pytest.fixture
def make_finding():
    """Factory for findings with sensible defaults."""

    def _make(
        repo: str = "demo-repo",
        rule_id: str = "has_changelog",
        severity: str = "high",
        improvement_type: str = "changelog",
        description: str = "Add a CHANGELOG.md",
    ) -> Finding:
        return Finding(
            id=finding_id(repo, rule_id),
            repo=repo,
            rule_id=rule_id,
            severity=severity,
            improvement_type=improvement_type,
            description=description,
            hiring_impact="test rationale",
        )

    return _make


@pytest.fixture
def make_repo_config(tmp_path):
    """Factory for repo configs backed by a real temporary directory."""

    def _make(
        name: str = "demo-repo",
        test_command: str | None = "true",
        allowed: tuple[str, ...] = (
            "docs",
            "changelog",
            "screenshot_instructions",
            "example",
            "test",
            "code_quality",
        ),
    ) -> RepoConfig:
        path = tmp_path / name
        path.mkdir(exist_ok=True)
        return RepoConfig(
            name=name,
            path=path,
            test_command=test_command,
            allowed_improvement_types=allowed,
        )

    return _make
