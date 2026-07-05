"""Auditor tests against tiny fixture repos built in tmp_path."""

from __future__ import annotations

from pathlib import Path

import pytest

from portfolio_agent import auditor
from portfolio_agent.auditor import finding_id, load_rules
from portfolio_agent.config import RepoConfig
from portfolio_agent.scanner import scan_repo

RULES_PATH = Path(__file__).resolve().parent.parent / "rules.yaml"


@pytest.fixture(scope="module")
def rules():
    return load_rules(RULES_PATH)


def build_repo(tmp_path: Path, name: str, files: dict[str, str]):
    """Create a fixture repo directory and return its inventory."""
    root = tmp_path / name
    root.mkdir()
    for rel, content in files.items():
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    cfg = RepoConfig(name=name, path=root, test_command="true",
                     allowed_improvement_types=("docs",))
    return scan_repo(cfg)


def fired(findings, rule_id):
    return any(f.rule_id == rule_id for f in findings)


FULL_README = """# Demo

![Tests](https://img.shields.io/badge/tests-12%20passing-green)

![screenshot](docs/screenshot.png)

## Quickstart

pip install demo

## Roadmap

- more things
"""


def test_bare_code_repo_fires_expected_rules(tmp_path, rules):
    inv = build_repo(tmp_path, "bare", {"main.py": "print('hi')\n"})
    findings = auditor.audit(inv, rules)
    for rule in (
        "has_changelog",
        "readme_has_screenshot",
        "examples_present",
        "has_tests",
        "test_count_reported",
        "readme_quickstart_present",
        "badges_present",
        "has_roadmap_issue_placeholder",
        "has_ci",
    ):
        assert fired(findings, rule), f"expected {rule} to fire"


def test_complete_repo_fires_nothing(tmp_path, rules):
    inv = build_repo(
        tmp_path,
        "complete",
        {
            "main.py": "print('hi')\n",
            "README.md": FULL_README,
            "CHANGELOG.md": "# Changelog\n",
            "tests/test_main.py": "def test_ok(): pass\n",
            "examples/demo.py": "print('demo')\n",
            ".github/workflows/ci.yml": "on: push\n",
        },
    )
    findings = auditor.audit(inv, rules)
    assert findings == []


def test_changelog_rule(tmp_path, rules):
    inv = build_repo(tmp_path, "haslog", {"main.py": "x=1\n", "CHANGELOG.md": "# log\n"})
    assert not fired(auditor.audit(inv, rules), "has_changelog")


def test_screenshot_rule_detects_readme_image(tmp_path, rules):
    with_img = build_repo(
        tmp_path, "img", {"README.md": "# X\n![shot](plots/out.png)\n"}
    )
    without_img = build_repo(tmp_path, "noimg", {"README.md": "# X\nplain text\n"})
    assert not fired(auditor.audit(with_img, rules), "readme_has_screenshot")
    assert fired(auditor.audit(without_img, rules), "readme_has_screenshot")


def test_quickstart_rule_matches_headings(tmp_path, rules):
    inv = build_repo(tmp_path, "qs", {"README.md": "# X\n\n## Getting started\nrun it\n"})
    assert not fired(auditor.audit(inv, rules), "readme_quickstart_present")


def test_test_count_badge_satisfies_rule(tmp_path, rules):
    inv = build_repo(
        tmp_path,
        "badge",
        {
            "main.py": "x=1\n",
            "README.md": "# X\n![Tests](https://img.shields.io/badge/tests-65%20passing-brightgreen)\n",
        },
    )
    findings = auditor.audit(inv, rules)
    assert not fired(findings, "test_count_reported")
    assert not fired(findings, "badges_present")


def test_requires_code_rules_skipped_for_profile_readme_repo(tmp_path, rules):
    inv = build_repo(tmp_path, "profile", {"README.md": "# Hi, I am a profile\n"})
    findings = auditor.audit(inv, rules)
    for rule in ("has_changelog", "has_tests", "examples_present", "has_ci",
                 "test_count_reported", "readme_quickstart_present"):
        assert not fired(findings, rule), f"{rule} should be skipped without code"
    assert fired(findings, "readme_has_screenshot")


def test_stale_rule_uses_days_since_commit(tmp_path, rules):
    inv = build_repo(tmp_path, "stale", {"main.py": "x=1\n"})
    inv.days_since_commit = 45
    assert fired(auditor.audit(inv, rules), "stale_over_30_days")
    inv.days_since_commit = 5
    assert not fired(auditor.audit(inv, rules), "stale_over_30_days")


def test_non_git_repo_is_not_stale(tmp_path, rules):
    inv = build_repo(tmp_path, "nogit", {"main.py": "x=1\n"})
    assert inv.days_since_commit is None
    assert not fired(auditor.audit(inv, rules), "stale_over_30_days")


def test_finding_ids_are_stable_and_distinct(tmp_path, rules):
    assert finding_id("repo-a", "has_changelog") == finding_id("repo-a", "has_changelog")
    assert finding_id("repo-a", "has_changelog") != finding_id("repo-b", "has_changelog")
    assert len(finding_id("repo-a", "has_changelog")) == 8


def test_findings_carry_metadata(tmp_path, rules):
    inv = build_repo(tmp_path, "meta", {"main.py": "x=1\n"})
    findings = auditor.audit(inv, rules)
    changelog = next(f for f in findings if f.rule_id == "has_changelog")
    assert changelog.repo == "meta"
    assert changelog.severity == "high"
    assert changelog.improvement_type == "changelog"
    assert changelog.hiring_impact
    assert changelog.id == finding_id("meta", "has_changelog")
