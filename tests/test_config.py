"""Config loading and validation tests."""

from __future__ import annotations

import pytest
import yaml

from portfolio_agent.config import (
    ConfigError,
    DEFAULT_PROTECTED_PATHS,
    load_config,
)


def write_config(tmp_path, data):
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump(data), encoding="utf-8")
    return path


def repo_entry(tmp_path, name="repo-a", **overrides):
    repo_dir = tmp_path / name
    repo_dir.mkdir(exist_ok=True)
    entry = {
        "name": name,
        "path": str(repo_dir),
        "test_command": "pytest -q",
        "allowed_improvement_types": ["docs", "test"],
    }
    entry.update(overrides)
    return entry


def test_valid_config_loads_with_defaults(tmp_path):
    path = write_config(tmp_path, {"repos": [repo_entry(tmp_path)]})
    config = load_config(path)
    assert config.max_diff_lines == 400
    assert config.max_files == 10
    assert config.model == "claude-sonnet-5"
    assert config.autopush is False
    assert config.claude_timeout_seconds == 300
    assert config.protected_paths == DEFAULT_PROTECTED_PATHS
    assert config.repos[0].name == "repo-a"


def test_caps_and_options_parsed(tmp_path):
    path = write_config(
        tmp_path,
        {
            "repos": [repo_entry(tmp_path)],
            "caps": {"max_diff_lines": 100, "max_files": 3},
            "model": "claude-opus-5",
            "autopush": True,
            "claude_timeout_seconds": 60,
            "protected_paths": ["secrets/"],
        },
    )
    config = load_config(path)
    assert config.max_diff_lines == 100
    assert config.max_files == 3
    assert config.model == "claude-opus-5"
    assert config.autopush is True
    assert config.claude_timeout_seconds == 60
    assert config.protected_paths == ("secrets/",)


def test_no_test_command_restricts_to_docs_only(tmp_path):
    entry = repo_entry(
        tmp_path,
        test_command=None,
        allowed_improvement_types=["docs", "code_quality"],
    )
    path = write_config(tmp_path, {"repos": [entry]})
    with pytest.raises(ConfigError, match="docs-type"):
        load_config(path)


def test_no_test_command_with_docs_types_is_valid(tmp_path):
    entry = repo_entry(
        tmp_path,
        test_command=None,
        allowed_improvement_types=["docs", "changelog", "screenshot_instructions"],
    )
    config = load_config(write_config(tmp_path, {"repos": [entry]}))
    assert config.repos[0].test_command is None


def test_unknown_improvement_type_rejected(tmp_path):
    entry = repo_entry(tmp_path, allowed_improvement_types=["docs", "rewrite_everything"])
    with pytest.raises(ConfigError, match="unknown improvement types"):
        load_config(write_config(tmp_path, {"repos": [entry]}))


def test_missing_repo_path_rejected(tmp_path):
    entry = repo_entry(tmp_path, path=str(tmp_path / "does-not-exist"))
    with pytest.raises(ConfigError, match="does not exist"):
        load_config(write_config(tmp_path, {"repos": [entry]}))


def test_empty_repos_rejected(tmp_path):
    with pytest.raises(ConfigError, match="repos"):
        load_config(write_config(tmp_path, {"repos": []}))


def test_duplicate_repo_names_rejected(tmp_path):
    entries = [repo_entry(tmp_path), repo_entry(tmp_path)]
    with pytest.raises(ConfigError, match="Duplicate"):
        load_config(write_config(tmp_path, {"repos": entries}))


def test_missing_config_file(tmp_path):
    with pytest.raises(ConfigError, match="not found"):
        load_config(tmp_path / "nope.yaml")


def test_repo_lookup(tmp_path):
    config = load_config(write_config(tmp_path, {"repos": [repo_entry(tmp_path)]}))
    assert config.repo("repo-a").name == "repo-a"
    with pytest.raises(ConfigError):
        config.repo("missing")
