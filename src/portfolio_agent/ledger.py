"""Persistent finding ledger (state/ledger.json).

Tracks every finding the agent has ever seen and its lifecycle:
proposed -> planned -> applied | skipped, plus a terminal declined state.
Declined findings are never re-proposed, ever. Applied findings are not
re-proposed either (the underlying rule may legitimately re-fire, but
the same finding ID stays settled).
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from .auditor import Finding

VALID_STATUSES = ("proposed", "planned", "applied", "declined", "skipped")
_TERMINAL = frozenset({"applied", "declined"})


class LedgerError(Exception):
    """Raised on an invalid status transition."""


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Ledger:
    """JSON-backed store of finding lifecycles."""

    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        self._data: dict[str, dict] = {}
        if self.path.exists():
            with open(self.path, encoding="utf-8") as fh:
                raw = json.load(fh)
            self._data = raw.get("findings", {})

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, "w", encoding="utf-8") as fh:
            json.dump({"findings": self._data}, fh, indent=2, sort_keys=True)
            fh.write("\n")

    # -- recording -----------------------------------------------------

    def record_finding(self, finding: Finding) -> str:
        """Register a finding from a fresh audit.

        New findings enter as 'proposed'. Existing entries keep terminal
        statuses (applied/declined); planned/skipped entries from earlier
        runs are re-opened as 'proposed'. Returns the current status.
        """
        entry = self._data.get(finding.id)
        if entry is None:
            self._data[finding.id] = {
                "repo": finding.repo,
                "rule_id": finding.rule_id,
                "severity": finding.severity,
                "improvement_type": finding.improvement_type,
                "description": finding.description,
                "status": "proposed",
                "first_seen": _now(),
                "updated": _now(),
                "commit_sha": None,
            }
            return "proposed"
        if entry["status"] not in _TERMINAL:
            entry["status"] = "proposed"
            entry["updated"] = _now()
        entry["last_seen"] = _now()
        return entry["status"]

    # -- transitions ---------------------------------------------------

    def _transition(self, finding_id: str, status: str, **extra) -> None:
        if status not in VALID_STATUSES:
            raise LedgerError(f"Invalid status: {status}")
        entry = self._data.get(finding_id)
        if entry is None:
            raise LedgerError(f"Unknown finding: {finding_id}")
        if entry["status"] == "declined" and status != "declined":
            raise LedgerError(f"Finding {finding_id} is declined and cannot be re-opened")
        entry["status"] = status
        entry["updated"] = _now()
        entry.update(extra)

    def mark_planned(self, finding_id: str) -> None:
        self._transition(finding_id, "planned")

    def mark_applied(self, finding_id: str, commit_sha: str) -> None:
        self._transition(finding_id, "applied", commit_sha=commit_sha)

    def mark_skipped(self, finding_id: str, reason: str = "") -> None:
        self._transition(finding_id, "skipped", skip_reason=reason)

    def mark_declined(self, finding_id: str) -> None:
        """Permanently veto a finding. Works even for IDs not yet seen."""
        if finding_id not in self._data:
            self._data[finding_id] = {
                "repo": None,
                "rule_id": None,
                "status": "declined",
                "first_seen": _now(),
                "updated": _now(),
                "commit_sha": None,
            }
        else:
            self._transition(finding_id, "declined")

    # -- queries ---------------------------------------------------------

    def status(self, finding_id: str) -> str | None:
        entry = self._data.get(finding_id)
        return entry["status"] if entry else None

    def is_declined(self, finding_id: str) -> bool:
        return self.status(finding_id) == "declined"

    def is_settled(self, finding_id: str) -> bool:
        """Declined or already applied — never propose again."""
        return self.status(finding_id) in _TERMINAL

    def entries(self, repo: str | None = None, status: str | None = None) -> dict[str, dict]:
        out = {}
        for fid, entry in self._data.items():
            if repo is not None and entry.get("repo") != repo:
                continue
            if status is not None and entry.get("status") != status:
                continue
            out[fid] = entry
        return out

    def history_summary(self) -> list[dict]:
        """Compact history for the strategist prompt."""
        return [
            {
                "id": fid,
                "repo": e.get("repo"),
                "rule": e.get("rule_id"),
                "status": e.get("status"),
                "updated": e.get("updated"),
            }
            for fid, e in sorted(self._data.items())
        ]
