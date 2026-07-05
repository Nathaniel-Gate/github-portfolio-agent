"""Claude client tests: availability probing, failure handling (mocked
subprocess), and JSON extraction. No real claude CLI is ever invoked."""

from __future__ import annotations

import json
import subprocess

import pytest

from portfolio_agent import claude_client
from portfolio_agent.claude_client import (
    ClaudeClient,
    ClaudeUnavailableError,
    DISABLE_ENV_VAR,
    extract_json,
)


def envelope(result_text: str, is_error: bool = False) -> str:
    return json.dumps({"result": result_text, "is_error": is_error})


class FakeProc:
    def __init__(self, returncode=0, stdout="", stderr=""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


# -- availability -------------------------------------------------------------


def test_unavailable_when_binary_missing(monkeypatch):
    monkeypatch.setattr(claude_client.shutil, "which", lambda _: None)
    assert not ClaudeClient().available()


def test_available_when_binary_found(monkeypatch):
    monkeypatch.setattr(claude_client.shutil, "which", lambda _: "/usr/bin/claude")
    monkeypatch.delenv(DISABLE_ENV_VAR, raising=False)
    assert ClaudeClient().available()


def test_env_kill_switch(monkeypatch):
    monkeypatch.setattr(claude_client.shutil, "which", lambda _: "/usr/bin/claude")
    monkeypatch.setenv(DISABLE_ENV_VAR, "1")
    assert not ClaudeClient().available()


# -- failure handling ----------------------------------------------------------


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(claude_client.shutil, "which", lambda _: "/usr/bin/claude")
    monkeypatch.delenv(DISABLE_ENV_VAR, raising=False)
    return ClaudeClient(timeout_seconds=5)


def test_nonzero_exit_raises_and_breaks_client(client, monkeypatch):
    monkeypatch.setattr(
        claude_client.subprocess, "run",
        lambda *a, **k: FakeProc(returncode=1, stderr="blocked"),
    )
    with pytest.raises(ClaudeUnavailableError):
        client.run("hello")
    # Any failure marks the client unavailable for the rest of the run.
    assert not client.available()


def test_timeout_raises_and_breaks_client(client, monkeypatch):
    def boom(*args, **kwargs):
        raise subprocess.TimeoutExpired(cmd="claude", timeout=5)

    monkeypatch.setattr(claude_client.subprocess, "run", boom)
    with pytest.raises(ClaudeUnavailableError):
        client.run("hello")
    assert not client.available()


def test_garbage_stdout_raises(client, monkeypatch):
    monkeypatch.setattr(
        claude_client.subprocess, "run",
        lambda *a, **k: FakeProc(stdout="not json at all"),
    )
    with pytest.raises(ClaudeUnavailableError):
        client.run("hello")


def test_error_envelope_raises(client, monkeypatch):
    monkeypatch.setattr(
        claude_client.subprocess, "run",
        lambda *a, **k: FakeProc(stdout=envelope("nope", is_error=True)),
    )
    with pytest.raises(ClaudeUnavailableError):
        client.run("hello")


def test_successful_run_returns_result_text(client, monkeypatch):
    monkeypatch.setattr(
        claude_client.subprocess, "run",
        lambda *a, **k: FakeProc(stdout=envelope("all done")),
    )
    result = client.run("hello")
    assert result.text == "all done"
    assert client.available()


def test_run_json_extracts_object(client, monkeypatch):
    payload = '{"selections": []}'
    monkeypatch.setattr(
        claude_client.subprocess, "run",
        lambda *a, **k: FakeProc(stdout=envelope(f"Here you go:\n```json\n{payload}\n```")),
    )
    assert client.run_json("hello") == {"selections": []}


def test_run_json_unparseable_raises(client, monkeypatch):
    monkeypatch.setattr(
        claude_client.subprocess, "run",
        lambda *a, **k: FakeProc(stdout=envelope("I could not decide.")),
    )
    with pytest.raises(ClaudeUnavailableError):
        client.run_json("hello")


def test_run_refused_when_unavailable(monkeypatch):
    monkeypatch.setattr(claude_client.shutil, "which", lambda _: None)
    with pytest.raises(ClaudeUnavailableError):
        ClaudeClient().run("hello")


# -- extract_json ---------------------------------------------------------------


def test_extract_json_bare():
    assert extract_json('{"a": 1}') == {"a": 1}


def test_extract_json_fenced():
    assert extract_json('```json\n{"a": 1}\n```') == {"a": 1}


def test_extract_json_embedded_in_prose():
    text = 'Sure! The plan is {"a": {"b": 2}} — done.'
    assert extract_json(text) == {"a": {"b": 2}}


def test_extract_json_with_braces_in_strings():
    text = 'prefix {"note": "curly } inside", "n": 1} suffix'
    assert extract_json(text) == {"note": "curly } inside", "n": 1}


def test_extract_json_none_found():
    with pytest.raises(ValueError):
        extract_json("no json here")
