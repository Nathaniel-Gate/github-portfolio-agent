"""Run reporting: markdown report, machine-readable JSONL, stdout table."""

from __future__ import annotations

import json
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from pathlib import Path


@dataclass
class RepoEntry:
    """One repository's outcome in this run."""

    repo: str
    findings_count: int = 0
    top_finding: str = "-"
    planned_action: str = "-"
    gate_status: str = "-"
    details: list[str] = field(default_factory=list)


@dataclass
class RunReport:
    """Accumulates run results and renders them in three formats."""

    mode: str
    started: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    entries: list[RepoEntry] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    llm_used: bool = False

    def add(self, entry: RepoEntry) -> None:
        self.entries.append(entry)

    def warn(self, message: str) -> None:
        self.warnings.append(message)

    # -- stdout table ----------------------------------------------------

    def format_table(self) -> str:
        headers = ("repo", "top finding", "planned action", "gate status")
        rows = [
            (e.repo, e.top_finding, e.planned_action, e.gate_status) for e in self.entries
        ] or [("(none)", "-", "-", "-")]
        widths = [
            max(len(headers[i]), *(len(str(row[i])) for row in rows)) for i in range(4)
        ]
        def fmt(row: tuple) -> str:
            return " | ".join(str(cell).ljust(widths[i]) for i, cell in enumerate(row))
        sep = "-+-".join("-" * w for w in widths)
        return "\n".join([fmt(headers), sep] + [fmt(row) for row in rows])

    # -- files -----------------------------------------------------------

    def _stamp(self) -> str:
        return self.started.strftime("%Y-%m-%d-%H%M")

    def write_markdown(self, logs_dir: Path) -> Path:
        logs_dir.mkdir(parents=True, exist_ok=True)
        path = logs_dir / f"run-{self._stamp()}.md"
        lines = [
            f"# Portfolio agent run — {self.started.strftime('%Y-%m-%d %H:%M UTC')}",
            "",
            f"- Mode: `{self.mode}`",
            f"- LLM (claude CLI) used: {'yes' if self.llm_used else 'no (deterministic fallback)'}",
            f"- Repos scanned: {len(self.entries)}",
            "",
        ]
        if self.warnings:
            lines += ["## Warnings", ""]
            lines += [f"- {w}" for w in self.warnings]
            lines.append("")
        lines += ["## Plan", ""]
        lines += [
            "| Repo | Findings | Top finding | Planned action | Gate status |",
            "|---|---|---|---|---|",
        ]
        for e in self.entries:
            lines.append(
                f"| {e.repo} | {e.findings_count} | {e.top_finding} "
                f"| {e.planned_action} | {e.gate_status} |"
            )
        lines.append("")
        for e in self.entries:
            if not e.details:
                continue
            lines += [f"## {e.repo}", ""]
            lines += [f"- {d}" for d in e.details]
            lines.append("")
        path.write_text("\n".join(lines), encoding="utf-8")
        return path

    def write_jsonl(self, logs_dir: Path) -> Path:
        logs_dir.mkdir(parents=True, exist_ok=True)
        path = logs_dir / f"run-{self._stamp()}.jsonl"
        with open(path, "w", encoding="utf-8") as fh:
            header = {
                "record": "run",
                "mode": self.mode,
                "started": self.started.isoformat(),
                "llm_used": self.llm_used,
                "warnings": self.warnings,
            }
            fh.write(json.dumps(header) + "\n")
            for e in self.entries:
                record = {"record": "repo", **asdict(e)}
                fh.write(json.dumps(record) + "\n")
        return path
