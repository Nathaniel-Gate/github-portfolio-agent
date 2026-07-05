"""Improver fallback tests and commit-message composition rules.

The LLM path is never exercised here; these tests pin down exactly what
happens when the claude CLI is unavailable: deterministic templates for
docs/changelog, refusal for code and tests.
"""

from __future__ import annotations

import pytest

from portfolio_agent import ops
from portfolio_agent.config import RepoConfig
from portfolio_agent.improvers import code_quality, docs, tests_improver
from portfolio_agent.scanner import scan_repo

PROTECTED = (".env*", "data/")


def make_repo(tmp_path, name, files):
    root = tmp_path / name
    root.mkdir()
    for rel, content in files.items():
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
    cfg = RepoConfig(name=name, path=root, test_command="true",
                     allowed_improvement_types=("docs", "changelog", "test",
                                                "code_quality",
                                                "screenshot_instructions"))
    return cfg, scan_repo(cfg)


def test_docs_fallback_appends_roadmap(tmp_path, make_finding):
    cfg, inv = make_repo(tmp_path, "r", {"README.md": "# Title\n\nBody.\n"})
    finding = make_finding(repo="r", rule_id="badges_present", improvement_type="docs")
    result = docs.apply(finding, inv, cfg, None, [finding], PROTECTED)
    assert result.changed and not result.used_llm
    text = (cfg.path / "README.md").read_text()
    assert "## Roadmap" in text
    assert finding.description in text


def test_docs_fallback_without_readme_skips(tmp_path, make_finding):
    cfg, inv = make_repo(tmp_path, "r", {"main.py": "x=1\n"})
    finding = make_finding(repo="r", improvement_type="docs")
    result = docs.apply(finding, inv, cfg, None, [finding], PROTECTED)
    assert not result.changed


def test_docs_fallback_does_not_duplicate_roadmap(tmp_path, make_finding):
    cfg, inv = make_repo(tmp_path, "r", {"README.md": "# T\n\n## Roadmap\n\n- x\n"})
    finding = make_finding(repo="r", improvement_type="docs")
    result = docs.apply(finding, inv, cfg, None, [finding], PROTECTED)
    assert not result.changed


def test_changelog_fallback_requires_git_history(tmp_path, make_finding):
    cfg, inv = make_repo(tmp_path, "r", {"main.py": "x=1\n"})
    finding = make_finding(repo="r", improvement_type="changelog")
    result = docs.apply(finding, inv, cfg, None, [finding], PROTECTED)
    assert not result.changed
    assert "git log unavailable" in result.notes


def test_changelog_fallback_never_overwrites_existing(tmp_path, make_finding):
    cfg, inv = make_repo(tmp_path, "r", {"CHANGELOG.md": "# mine\n"})
    finding = make_finding(repo="r", improvement_type="changelog")
    result = docs.apply(finding, inv, cfg, None, [finding], PROTECTED)
    assert not result.changed
    assert (cfg.path / "CHANGELOG.md").read_text() == "# mine\n"


def test_screenshot_instructions_skipped_without_llm(tmp_path, make_finding):
    cfg, inv = make_repo(tmp_path, "r", {"README.md": "# T\n"})
    finding = make_finding(repo="r", rule_id="readme_has_screenshot",
                           improvement_type="screenshot_instructions")
    result = docs.apply(finding, inv, cfg, None, [finding], PROTECTED)
    assert not result.changed
    assert "LLM-only" in result.notes


def test_code_quality_never_templated(tmp_path, make_finding):
    cfg, inv = make_repo(tmp_path, "r", {"main.py": "x=1\n"})
    finding = make_finding(repo="r", rule_id="has_ci", improvement_type="code_quality")
    result = code_quality.apply(finding, inv, cfg, None, [finding], PROTECTED)
    assert not result.changed
    assert "LLM-only" in result.notes


def test_tests_never_templated(tmp_path, make_finding):
    cfg, inv = make_repo(tmp_path, "r", {"main.py": "x=1\n"})
    finding = make_finding(repo="r", rule_id="has_tests", improvement_type="test")
    result = tests_improver.apply(finding, inv, cfg, None, [finding], PROTECTED)
    assert not result.changed
    assert "LLM-only" in result.notes


# -- commit message rules --------------------------------------------------


def test_compose_commit_message_format():
    message = ops.compose_commit_message("docs", "add a changelog", "ab12cd34")
    assert message.startswith("docs: add a changelog [finding ab12cd34]")
    assert ops.AGENT_TRAILER in message


def test_commit_refuses_message_without_finding_reference(tmp_path):
    with pytest.raises(ops.OpsError, match="finding ID"):
        ops.commit(tmp_path, f"docs: something\n\n{ops.AGENT_TRAILER}")


def test_commit_refuses_message_without_trailer(tmp_path):
    with pytest.raises(ops.OpsError, match="trailer"):
        ops.commit(tmp_path, "docs: something [finding ab12cd34]")


def test_roadmap_body_lists_findings():
    body = ops.build_roadmap_body(
        [{"id": "ab12cd34", "description": "Add examples"}],
        [{"id": "ef56ab78", "description": "Add changelog", "commit_sha": "1234567890"}],
    )
    assert "- [ ] `ab12cd34` Add examples" in body
    assert "- [x] `ef56ab78` Add changelog (1234567)" in body


def test_roadmap_body_when_clean():
    body = ops.build_roadmap_body([], [])
    assert "No open findings" in body
