"""Gate tests: secret patterns, diff caps, protected paths, empty diff,
finding references, and test execution."""

from __future__ import annotations

import pytest

from portfolio_agent import gates

# One concrete sample per shipped generic secret pattern. Tests pass
# private_patterns=() so results never depend on this machine's
# state/private_patterns.txt.
SECRET_SAMPLES = [
    ("anthropic_key", "ANTHROPIC_API_KEY=sk-ant-abc123"),
    ("github_token", "token = ghp_Zz9AbCdEf"),
    ("github_pat", "auth github_pat_11AAAA"),
    ("aws_key", "aws_access_key_id = AKIAIOSFODNN7EXAMPLE"),
    ("private_key", "-----BEGIN RSA PRIVATE KEY-----"),
    ("google_sheet", "see https://docs.google.com/spreadsheets/d/abc123/edit"),
    ("email_address", "contact jane.doe@example.com for access"),
    ("phone_number", "call 07700900123 today"),
    ("phone_number", "call +44 7700 900123 today"),
    ("phone_number", "US line 555-867-5309 ext 2"),
]


@pytest.mark.parametrize("expected,text", SECRET_SAMPLES)
def test_generic_secret_pattern_detected(expected, text):
    result = gates.scan_for_secrets(f"+ some diff line with {text}", private_patterns=())
    assert not result.passed
    assert expected in result.detail


def test_clean_diff_passes_secret_scan():
    diff = "+ Added a quickstart section\n+ pip install -r requirements.txt\n"
    assert gates.scan_for_secrets(diff, private_patterns=()).passed


def test_phone_pattern_ignores_dates_and_versions():
    diff = "+ Changelog 2026-07-05: bumped to v1.2.3 (build 20260705)\n"
    assert gates.scan_for_secrets(diff, private_patterns=()).passed


def test_secret_scan_reports_all_matches():
    result = gates.scan_for_secrets(
        "+ mail root@corp.example and sk-ant-key", private_patterns=()
    )
    assert not result.passed
    for name in ("email_address", "anthropic_key"):
        assert name in result.detail


# -- private pattern file ------------------------------------------------------


@pytest.fixture
def private_file(tmp_path):
    """A fixture-created private pattern file with fake identifiers."""
    path = tmp_path / "private_patterns.txt"
    path.write_text(
        "# fake personal blocklist\n"
        "\n"
        "acmecorp\n"
        "8005550100\n"
        "secret_master\\.yaml\n"
    )
    return path


def test_load_private_patterns_parses_file(private_file):
    patterns = gates.load_private_patterns(private_file)
    assert len(patterns) == 3
    # Names are line numbers, never the pattern text itself.
    assert [name for name, _ in patterns] == [
        "private_line3",
        "private_line4",
        "private_line5",
    ]


def test_load_private_patterns_missing_file_is_empty(tmp_path):
    assert gates.load_private_patterns(tmp_path / "nope.txt") == ()


def test_load_private_patterns_invalid_regex_raises(tmp_path):
    bad = tmp_path / "private_patterns.txt"
    bad.write_text("valid\n([unclosed\n")
    with pytest.raises(ValueError, match="line 2|:2:"):
        gates.load_private_patterns(bad)


def test_private_pattern_detected_case_insensitively(private_file):
    patterns = gates.load_private_patterns(private_file)
    result = gates.scan_for_secrets("+ built for AcmeCorp Ltd", private_patterns=patterns)
    assert not result.passed
    assert "private_line3" in result.detail
    # Detail must not leak the private pattern text.
    assert "acmecorp" not in result.detail.lower()


def test_private_pattern_regex_form(private_file):
    patterns = gates.load_private_patterns(private_file)
    result = gates.scan_for_secrets("+ loads secret_master.yaml", private_patterns=patterns)
    assert not result.passed
    assert "private_line5" in result.detail


def test_scan_defaults_to_private_patterns_file(private_file, monkeypatch):
    monkeypatch.setattr(gates, "PRIVATE_PATTERNS_FILE", private_file)
    assert not gates.scan_for_secrets("+ shipped to acmecorp").passed
    assert gates.scan_for_secrets("+ harmless line").passed


def test_missing_private_file_still_scans_generics(tmp_path, monkeypatch):
    monkeypatch.setattr(gates, "PRIVATE_PATTERNS_FILE", tmp_path / "absent.txt")
    assert not gates.scan_for_secrets("+ key sk-ant-xyz").passed
    assert gates.scan_for_secrets("+ harmless line").passed


# -- diff caps ---------------------------------------------------------------


def test_count_diff_lines_ignores_headers():
    diff = "--- a/f\n+++ b/f\n@@\n+added\n-removed\n context\n"
    assert gates.count_diff_lines(diff) == 2


def test_diff_caps_pass_within_limits():
    diff = "\n".join(f"+line {i}" for i in range(10))
    assert gates.check_diff_caps(diff, ["a.md"], max_diff_lines=400, max_files=10).passed


def test_diff_caps_fail_on_too_many_lines():
    diff = "\n".join(f"+line {i}" for i in range(401))
    result = gates.check_diff_caps(diff, ["a.md"], max_diff_lines=400, max_files=10)
    assert not result.passed
    assert "401" in result.detail


def test_diff_caps_fail_on_too_many_files():
    files = [f"f{i}.md" for i in range(11)]
    result = gates.check_diff_caps("+x", files, max_diff_lines=400, max_files=10)
    assert not result.passed
    assert "11 files" in result.detail


# -- protected paths ----------------------------------------------------------

PROTECTED = (".env*", "data/", "*.pem", "credentials*", ".git/")


@pytest.mark.parametrize(
    "path",
    [
        ".env",
        ".env.local",
        "config/.env.production",
        "data/transactions.csv",
        "server/data/store.json",
        "keys/server.pem",
        "credentials.json",
        ".git/config",
    ],
)
def test_protected_path_blocked(path):
    result = gates.check_protected_paths([path], PROTECTED)
    assert not result.passed
    assert path in result.detail


@pytest.mark.parametrize("path", ["README.md", "src/main.py", "docs/environment.md"])
def test_unprotected_path_allowed(path):
    assert gates.check_protected_paths([path], PROTECTED).passed


# -- empty diff / finding reference -------------------------------------------


def test_empty_diff_refused():
    assert not gates.check_nonempty_diff("").passed
    assert not gates.check_nonempty_diff("   \n  ").passed


def test_nonempty_diff_accepted():
    assert gates.check_nonempty_diff("+real change").passed


def test_commit_without_finding_reference_refused():
    assert not gates.check_finding_reference("docs: add changelog").passed


def test_commit_with_finding_reference_accepted():
    assert gates.check_finding_reference("docs: add changelog [finding ab12cd34]").passed


def test_malformed_finding_reference_refused():
    assert not gates.check_finding_reference("docs: fix [finding XYZ]").passed


# -- test runner gate ----------------------------------------------------------


def test_run_tests_no_command_passes_vacuously(tmp_path):
    result = gates.run_tests(tmp_path, None)
    assert result.passed
    assert "no test command" in result.detail


def test_run_tests_green(tmp_path):
    assert gates.run_tests(tmp_path, "exit 0").passed


def test_run_tests_red(tmp_path):
    result = gates.run_tests(tmp_path, "echo boom; exit 3")
    assert not result.passed
    assert "exit 3" in result.detail
    assert "boom" in result.detail


# -- combined ------------------------------------------------------------------


def test_run_all_diff_gates_all_pass():
    results = gates.run_all_diff_gates(
        "+harmless docs line", ["README.md"], PROTECTED, 400, 10, private_patterns=()
    )
    assert all(r.passed for r in results)
    assert {r.gate for r in results} == {
        "nonempty_diff",
        "protected_paths",
        "secret_scan",
        "diff_caps",
    }


def test_run_all_diff_gates_reports_failures():
    results = gates.run_all_diff_gates(
        "+key sk-ant-secret", [".env"], PROTECTED, 400, 10, private_patterns=()
    )
    failed = {r.gate for r in results if not r.passed}
    assert failed == {"protected_paths", "secret_scan"}
