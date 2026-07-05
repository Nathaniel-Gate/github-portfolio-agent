"""Subprocess wrapper around the headless Claude Code CLI (``claude -p``).

Design contract: any failure whatsoever — binary missing, non-zero exit,
timeout, unparseable output — marks the client unavailable and raises
``ClaudeUnavailableError``. Callers must always have a deterministic
fallback (strategist) or must refuse to act (code-changing improvers).

Note on nested execution: when this agent is itself launched from inside
a Claude Code session, the nested ``claude`` subprocess may be blocked or
misbehave. That is treated exactly like any other failure. Normal usage
is from a regular shell or cron.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from dataclasses import dataclass

DISABLE_ENV_VAR = "PORTFOLIO_AGENT_DISABLE_CLAUDE"


class ClaudeUnavailableError(Exception):
    """The claude CLI could not produce a usable result."""


@dataclass
class ClaudeResult:
    """Successful CLI invocation."""

    text: str
    raw: dict


def extract_json(text: str) -> dict:
    """Extract the first JSON object from free-form model output.

    Handles bare JSON, fenced ```json blocks, and JSON embedded in prose.
    Raises ValueError if no parseable object is found.
    """
    text = text.strip()
    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            return parsed
    except (json.JSONDecodeError, ValueError):
        pass

    # Scan for a balanced top-level object.
    start = text.find("{")
    while start != -1:
        depth = 0
        in_string = False
        escaped = False
        for i in range(start, len(text)):
            ch = text[i]
            if escaped:
                escaped = False
                continue
            if ch == "\\":
                escaped = True
                continue
            if ch == '"':
                in_string = not in_string
                continue
            if in_string:
                continue
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    candidate = text[start : i + 1]
                    try:
                        parsed = json.loads(candidate)
                        if isinstance(parsed, dict):
                            return parsed
                    except (json.JSONDecodeError, ValueError):
                        break
        start = text.find("{", start + 1)
    raise ValueError("No JSON object found in model output")


class ClaudeClient:
    """Thin, failure-tolerant wrapper for ``claude -p``."""

    def __init__(
        self,
        model: str = "claude-sonnet-5",
        timeout_seconds: int = 300,
        executable: str = "claude",
    ) -> None:
        self.model = model
        self.timeout_seconds = timeout_seconds
        self.executable = executable
        self._broken = False

    def available(self) -> bool:
        """Cheap availability probe: env kill-switch, binary on PATH, and
        no prior hard failure this run."""
        if self._broken:
            return False
        if os.environ.get(DISABLE_ENV_VAR):
            return False
        return shutil.which(self.executable) is not None

    def run(
        self,
        prompt: str,
        cwd: str | None = None,
        permission_mode: str | None = None,
        extra_args: tuple[str, ...] = (),
    ) -> ClaudeResult:
        """Run one headless prompt; raise ClaudeUnavailableError on any failure."""
        if not self.available():
            raise ClaudeUnavailableError("claude CLI unavailable")

        cmd = [
            self.executable,
            "-p",
            prompt,
            "--output-format",
            "json",
            "--model",
            self.model,
        ]
        if permission_mode:
            cmd += ["--permission-mode", permission_mode]
        cmd += list(extra_args)

        try:
            proc = subprocess.run(
                cmd,
                cwd=cwd,
                capture_output=True,
                text=True,
                timeout=self.timeout_seconds,
                env=os.environ.copy(),
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            self._broken = True
            raise ClaudeUnavailableError(f"claude CLI failed to run: {exc}") from exc

        if proc.returncode != 0:
            self._broken = True
            raise ClaudeUnavailableError(
                f"claude exited {proc.returncode}: {(proc.stderr or proc.stdout)[:500]}"
            )

        try:
            envelope = json.loads(proc.stdout)
        except (json.JSONDecodeError, ValueError) as exc:
            self._broken = True
            raise ClaudeUnavailableError("claude output was not valid JSON") from exc

        if not isinstance(envelope, dict) or envelope.get("is_error"):
            self._broken = True
            raise ClaudeUnavailableError("claude reported an error result")

        result_text = envelope.get("result", "")
        if not isinstance(result_text, str):
            result_text = json.dumps(result_text)
        return ClaudeResult(text=result_text, raw=envelope)

    def run_json(self, prompt: str, cwd: str | None = None) -> dict:
        """Run a prompt whose answer must be a JSON object."""
        result = self.run(prompt, cwd=cwd)
        try:
            return extract_json(result.text)
        except ValueError as exc:
            raise ClaudeUnavailableError("claude returned unparseable JSON") from exc
