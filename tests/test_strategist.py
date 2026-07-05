"""Strategist tests: deterministic fallback ordering and LLM-path validation."""

from __future__ import annotations

from portfolio_agent import strategist
from portfolio_agent.claude_client import ClaudeClient, ClaudeUnavailableError


class FakeClaude(ClaudeClient):
    """A client whose availability and JSON response are scripted."""

    def __init__(self, response=None, fail=False, is_available=True):
        super().__init__()
        self._response = response
        self._fail = fail
        self._is_available = is_available

    def available(self):
        return self._is_available

    def run_json(self, prompt, cwd=None):
        if self._fail:
            raise ClaudeUnavailableError("scripted failure")
        return self._response


def build_inputs(make_finding, make_repo_config, rules, repo="demo-repo"):
    findings = [
        make_finding(repo=repo, rule_id=r, improvement_type=t, severity=s)
        for r, t, s in rules
    ]
    cfg = make_repo_config(name=repo)
    return {repo: findings}, {repo: cfg}


ALL_RULES = [
    ("has_ci", "code_quality", "low"),
    ("badges_present", "docs", "low"),
    ("test_count_reported", "docs", "low"),
    ("has_tests", "test", "high"),
    ("examples_present", "example", "medium"),
    ("stale_over_30_days", "docs", "medium"),
    ("readme_has_screenshot", "screenshot_instructions", "high"),
    ("has_changelog", "changelog", "high"),
]


def test_fallback_priority_order(make_finding, make_repo_config):
    """Changelog > screenshot > stale > examples > test gaps > the rest."""
    rules = list(ALL_RULES)
    expected_order = [
        "has_changelog",
        "readme_has_screenshot",
        "stale_over_30_days",
        "examples_present",
        "has_tests",
        "test_count_reported",
        "badges_present",
        "has_ci",
    ]
    for expected in expected_order:
        findings_by_repo, repo_configs = build_inputs(
            make_finding, make_repo_config, rules
        )
        (selection,) = strategist.fallback_select(findings_by_repo, repo_configs)
        assert selection.finding.rule_id == expected
        assert selection.source == "fallback"
        rules = [r for r in rules if r[0] != expected]


def test_fallback_respects_allowed_types(make_finding, make_repo_config):
    findings_by_repo = {
        "docs-only": [
            make_finding(repo="docs-only", rule_id="has_tests",
                         improvement_type="test", severity="high"),
            make_finding(repo="docs-only", rule_id="badges_present",
                         improvement_type="docs", severity="low"),
        ]
    }
    repo_configs = {"docs-only": make_repo_config(name="docs-only",
                                                  test_command=None,
                                                  allowed=("docs",))}
    (selection,) = strategist.fallback_select(findings_by_repo, repo_configs)
    assert selection.finding.rule_id == "badges_present"


def test_fallback_selects_one_per_repo(make_finding, make_repo_config):
    findings_by_repo = {
        "repo-a": [make_finding(repo="repo-a", rule_id="has_changelog")],
        "repo-b": [make_finding(repo="repo-b", rule_id="has_changelog")],
    }
    repo_configs = {
        "repo-a": make_repo_config(name="repo-a"),
        "repo-b": make_repo_config(name="repo-b"),
    }
    selections = strategist.fallback_select(findings_by_repo, repo_configs)
    assert sorted(s.repo for s in selections) == ["repo-a", "repo-b"]


def test_select_without_client_uses_fallback(make_finding, make_repo_config):
    findings_by_repo, repo_configs = build_inputs(
        make_finding, make_repo_config, [("has_changelog", "changelog", "high")]
    )
    (selection,) = strategist.select(findings_by_repo, repo_configs, [], claude=None)
    assert selection.source == "fallback"


def test_select_with_failing_client_falls_back(make_finding, make_repo_config):
    findings_by_repo, repo_configs = build_inputs(
        make_finding, make_repo_config, [("has_changelog", "changelog", "high")]
    )
    (selection,) = strategist.select(
        findings_by_repo, repo_configs, [], claude=FakeClaude(fail=True)
    )
    assert selection.source == "fallback"


def test_select_uses_valid_llm_response(make_finding, make_repo_config):
    findings_by_repo, repo_configs = build_inputs(
        make_finding,
        make_repo_config,
        [("has_changelog", "changelog", "high"), ("badges_present", "docs", "low")],
    )
    badge = next(
        f for f in findings_by_repo["demo-repo"] if f.rule_id == "badges_present"
    )
    claude = FakeClaude(response={
        "selections": [
            {"repo": "demo-repo", "finding_id": badge.id, "reason": "badges first"}
        ]
    })
    (selection,) = strategist.select(findings_by_repo, repo_configs, [], claude=claude)
    assert selection.source == "llm"
    assert selection.finding.id == badge.id
    assert selection.reason == "badges first"


def test_select_rejects_invalid_llm_finding_id(make_finding, make_repo_config):
    findings_by_repo, repo_configs = build_inputs(
        make_finding, make_repo_config, [("has_changelog", "changelog", "high")]
    )
    claude = FakeClaude(response={
        "selections": [{"repo": "demo-repo", "finding_id": "ffffffff", "reason": "x"}]
    })
    (selection,) = strategist.select(findings_by_repo, repo_configs, [], claude=claude)
    assert selection.source == "fallback"


def test_select_rejects_malformed_llm_response(make_finding, make_repo_config):
    findings_by_repo, repo_configs = build_inputs(
        make_finding, make_repo_config, [("has_changelog", "changelog", "high")]
    )
    claude = FakeClaude(response={"selections": "not-a-list"})
    (selection,) = strategist.select(findings_by_repo, repo_configs, [], claude=claude)
    assert selection.source == "fallback"


def test_select_with_no_findings_returns_empty(make_repo_config):
    assert strategist.select({"repo-a": []}, {"repo-a": make_repo_config(name="repo-a")},
                             [], claude=None) == []
