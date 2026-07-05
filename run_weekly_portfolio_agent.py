#!/usr/bin/env python3
"""Weekly GitHub portfolio improvement agent — CLI entry point.

Modes:
  (default) --dry-run   scan -> audit -> plan; report only, zero repo writes
            --apply     apply at most ONE gated improvement per repo, commit locally
            --push      push unpushed agent commits and sync roadmap issues
            --status    show ledger state and unpushed commits
            --decline   permanently veto a finding ID

The agent never pushes during --apply (unless config sets autopush: true)
and never rewrites history.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from portfolio_agent import auditor, gates, ops, strategist  # noqa: E402
from portfolio_agent.auditor import Finding  # noqa: E402
from portfolio_agent.claude_client import ClaudeClient  # noqa: E402
from portfolio_agent.config import AgentConfig, ConfigError, load_config  # noqa: E402
from portfolio_agent.improvers import docs, code_quality, tests_improver  # noqa: E402
from portfolio_agent.ledger import Ledger, LedgerError  # noqa: E402
from portfolio_agent.report import RepoEntry, RunReport  # noqa: E402
from portfolio_agent.scanner import RepoInventory, scan_repo  # noqa: E402

STATE_DIR = ROOT / "state"
LOGS_DIR = ROOT / "logs"

IMPROVER_DISPATCH = {
    "docs": docs.apply,
    "changelog": docs.apply,
    "screenshot_instructions": docs.apply,
    "example": docs.apply,
    "code_quality": code_quality.apply,
    "test": tests_improver.apply,
}

COMMIT_KIND = {
    "docs": "docs",
    "changelog": "docs",
    "screenshot_instructions": "docs",
    "example": "docs",
    "test": "test",
    "code_quality": "refactor",
}


def _gather(
    config: AgentConfig,
    rules: list[auditor.Rule],
    ledger: Ledger,
    repo_filter: str | None,
    report: RunReport,
) -> dict[str, tuple[RepoInventory, list[Finding]]]:
    """Scan and audit every (non-dirty) target repo; record findings."""
    gathered: dict[str, tuple[RepoInventory, list[Finding]]] = {}
    for repo_cfg in config.repos:
        if repo_filter and repo_cfg.name != repo_filter:
            continue
        inventory = scan_repo(repo_cfg)
        if inventory.dirty:
            report.warn(
                f"{repo_cfg.name}: working tree is dirty — skipping this repo "
                "(the agent only operates on clean trees)"
            )
            report.add(
                RepoEntry(
                    repo=repo_cfg.name,
                    top_finding="-",
                    planned_action="skipped",
                    gate_status="skipped: dirty working tree",
                )
            )
            continue
        findings = auditor.audit(inventory, rules)
        active = [f for f in findings if not ledger.is_settled(f.id)]
        for finding in active:
            ledger.record_finding(finding)
        gathered[repo_cfg.name] = (inventory, active)
    return gathered


def _make_plan(
    config: AgentConfig,
    gathered: dict[str, tuple[RepoInventory, list[Finding]]],
    ledger: Ledger,
    claude: ClaudeClient | None,
) -> list[strategist.Selection]:
    findings_by_repo = {name: findings for name, (_, findings) in gathered.items()}
    repo_configs = {r.name: r for r in config.repos}
    return strategist.select(findings_by_repo, repo_configs, ledger.history_summary(), claude)


def _plan_entries(
    gathered: dict[str, tuple[RepoInventory, list[Finding]]],
    selections: list[strategist.Selection],
    gate_status: str,
) -> list[RepoEntry]:
    by_repo = {s.repo: s for s in selections}
    entries = []
    for name, (_, findings) in gathered.items():
        selection = by_repo.get(name)
        if selection:
            f = selection.finding
            entry = RepoEntry(
                repo=name,
                findings_count=len(findings),
                top_finding=f"{f.rule_id} ({f.id})",
                planned_action=f"{f.improvement_type}: {f.description}",
                gate_status=gate_status,
                details=[
                    f"Selected finding `{f.id}` — {f.description}",
                    f"Hiring impact: {f.hiring_impact}",
                    f"Selection source: {selection.source} — {selection.reason}",
                ]
                + [f"Open finding `{x.id}` ({x.rule_id}, {x.severity}): {x.description}"
                   for x in findings],
            )
        else:
            entry = RepoEntry(
                repo=name,
                findings_count=len(findings),
                top_finding="-",
                planned_action="no action this week",
                gate_status="-",
                details=[
                    f"Open finding `{x.id}` ({x.rule_id}, {x.severity}): {x.description}"
                    for x in findings
                ],
            )
        entries.append(entry)
    return entries


def _finalize(report: RunReport, ledger: Ledger) -> None:
    ledger.save()
    md_path = report.write_markdown(LOGS_DIR)
    report.write_jsonl(LOGS_DIR)
    print(report.format_table())
    for warning in report.warnings:
        print(f"WARNING: {warning}", file=sys.stderr)
    print(f"\nReport written to {md_path}")


# -- modes ----------------------------------------------------------------


def cmd_dry_run(config: AgentConfig, rules, ledger: Ledger, repo_filter: str | None) -> int:
    report = RunReport(mode="dry-run")
    claude = ClaudeClient(model=config.model, timeout_seconds=config.claude_timeout_seconds)
    gathered = _gather(config, rules, ledger, repo_filter, report)
    selections = _make_plan(config, gathered, ledger, claude)
    report.llm_used = any(s.source == "llm" for s in selections)
    for entry in _plan_entries(gathered, selections, "dry-run (no writes)"):
        report.add(entry)
    _finalize(report, ledger)
    return 0


def cmd_apply(config: AgentConfig, rules, ledger: Ledger, repo_filter: str | None) -> int:
    report = RunReport(mode="apply")
    claude = ClaudeClient(model=config.model, timeout_seconds=config.claude_timeout_seconds)
    gathered = _gather(config, rules, ledger, repo_filter, report)
    selections = _make_plan(config, gathered, ledger, claude)
    report.llm_used = any(s.source == "llm" for s in selections)
    selected_repos = {s.repo: s for s in selections}

    for name, (inventory, findings) in gathered.items():
        selection = selected_repos.get(name)
        if selection is None:
            report.add(RepoEntry(repo=name, findings_count=len(findings),
                                 planned_action="no action this week"))
            continue
        repo_cfg = config.repo(name)
        finding = selection.finding
        entry = RepoEntry(
            repo=name,
            findings_count=len(findings),
            top_finding=f"{finding.rule_id} ({finding.id})",
            planned_action=f"{finding.improvement_type}: {finding.description}",
        )
        report.add(entry)
        ledger.mark_planned(finding.id)

        baseline = gates.run_tests(repo_cfg.path, repo_cfg.test_command)
        if not baseline:
            entry.gate_status = "skipped: baseline tests red"
            entry.details.append(f"Baseline test failure: {baseline.detail}")
            report.warn(f"{name}: baseline tests are red — repo skipped")
            ledger.mark_skipped(finding.id, "baseline tests red")
            continue

        pre_untracked = ops.untracked_files(repo_cfg.path)
        improver = IMPROVER_DISPATCH[finding.improvement_type]
        result = improver(
            finding, inventory, repo_cfg, claude, findings, config.protected_paths
        )
        if result.used_llm:
            report.llm_used = True

        if not result.changed:
            ops.revert_working_tree(repo_cfg.path, pre_untracked)
            entry.gate_status = f"skipped: {result.notes}"
            ledger.mark_skipped(finding.id, result.notes)
            continue

        ops.stage_all(repo_cfg.path)
        diff = ops.staged_diff(repo_cfg.path)
        changed_files = ops.staged_files(repo_cfg.path)
        gate_results = gates.run_all_diff_gates(
            diff, changed_files, config.protected_paths,
            config.max_diff_lines, config.max_files,
        )
        failed = [g for g in gate_results if not g.passed]
        if not failed:
            after = gates.run_tests(repo_cfg.path, repo_cfg.test_command)
            if not after:
                failed.append(after)
        if failed:
            ops.revert_working_tree(repo_cfg.path, pre_untracked)
            reasons = "; ".join(f"{g.gate}: {g.detail}" for g in failed)
            entry.gate_status = f"reverted: {reasons}"
            entry.details.append(f"Gate failure, working tree reverted: {reasons}")
            ledger.mark_skipped(finding.id, reasons)
            continue

        message = ops.compose_commit_message(
            COMMIT_KIND[finding.improvement_type], finding.description, finding.id
        )
        sha = ops.commit(repo_cfg.path, message)
        ledger.mark_applied(finding.id, sha)
        entry.gate_status = "applied"
        entry.details.append(f"Committed {sha[:9]} ({len(changed_files)} files, "
                             f"{gates.count_diff_lines(diff)} diff lines)")

        if config.autopush:
            try:
                ops.push(repo_cfg.path)
                entry.details.append("Pushed to origin (autopush enabled)")
                _sync_roadmap(repo_cfg.path, name, ledger, entry)
            except ops.OpsError as exc:
                report.warn(f"{name}: autopush failed: {exc}")

    _finalize(report, ledger)
    return 0


def _sync_roadmap(repo_path: Path, name: str, ledger: Ledger, entry: RepoEntry) -> None:
    if not ops.gh_available():
        entry.details.append("gh CLI unavailable; roadmap issue not synced")
        return
    open_findings = [
        {"id": fid, **e}
        for status in ("proposed", "planned", "skipped")
        for fid, e in ledger.entries(repo=name, status=status).items()
    ]
    applied = [{"id": fid, **e} for fid, e in ledger.entries(repo=name, status="applied").items()]
    body = ops.build_roadmap_body(open_findings, applied)
    action = ops.sync_roadmap_issue(repo_path, body)
    entry.details.append(f"Roadmap issue {action}")


def cmd_push(config: AgentConfig, ledger: Ledger, repo_filter: str | None) -> int:
    report = RunReport(mode="push")
    for repo_cfg in config.repos:
        if repo_filter and repo_cfg.name != repo_filter:
            continue
        entry = RepoEntry(repo=repo_cfg.name)
        report.add(entry)
        commits = ops.unpushed_commits(repo_cfg.path)
        if commits is None:
            entry.gate_status = "no upstream configured"
            continue
        agent_commits = [c for c in commits if c.is_agent]
        if not agent_commits:
            entry.gate_status = "nothing to push"
            continue
        entry.planned_action = f"push {len(agent_commits)} agent commit(s)"
        for c in agent_commits:
            entry.details.append(f"{c.sha[:9]} {c.subject}")
        try:
            ops.push(repo_cfg.path)
            entry.gate_status = "pushed"
            _sync_roadmap(repo_cfg.path, repo_cfg.name, ledger, entry)
        except ops.OpsError as exc:
            entry.gate_status = f"push failed: {exc}"
            report.warn(f"{repo_cfg.name}: {exc}")
    _finalize(report, ledger)
    return 0


def cmd_status(config: AgentConfig, ledger: Ledger) -> int:
    print("Ledger:")
    entries = ledger.entries()
    if not entries:
        print("  (empty)")
    by_repo: dict[str, list[tuple[str, dict]]] = {}
    for fid, e in sorted(entries.items()):
        by_repo.setdefault(e.get("repo") or "(unknown)", []).append((fid, e))
    for repo, items in sorted(by_repo.items()):
        print(f"  {repo}:")
        for fid, e in items:
            sha = f" commit={e['commit_sha'][:9]}" if e.get("commit_sha") else ""
            print(f"    {fid}  {e.get('status'):9}  {e.get('rule_id') or '-'}{sha}")
    print("\nUnpushed commits:")
    for repo_cfg in config.repos:
        commits = ops.unpushed_commits(repo_cfg.path)
        if commits is None:
            print(f"  {repo_cfg.name}: no upstream configured")
            continue
        agent = [c for c in commits if c.is_agent]
        other = len(commits) - len(agent)
        line = f"  {repo_cfg.name}: {len(agent)} agent, {other} other"
        print(line)
        for c in agent:
            print(f"    {c.sha[:9]} {c.subject}")
    return 0


def cmd_decline(ledger: Ledger, finding_id: str) -> int:
    ledger.mark_declined(finding_id)
    ledger.save()
    print(f"Finding {finding_id} permanently declined; it will never be re-proposed.")
    return 0


# -- main -------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Weekly GitHub portfolio improvement agent",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true",
                      help="scan, audit and plan only (default)")
    mode.add_argument("--apply", action="store_true",
                      help="apply at most one gated improvement per repo (local commits only)")
    mode.add_argument("--push", action="store_true",
                      help="push unpushed agent commits and sync roadmap issues")
    mode.add_argument("--status", action="store_true",
                      help="show ledger state and unpushed commits")
    mode.add_argument("--decline", metavar="FINDING_ID",
                      help="permanently veto a finding ID")
    parser.add_argument("--repo", help="limit to one repo by name")
    parser.add_argument("--config", default=str(ROOT / "config.yaml"),
                        help="path to config.yaml")
    parser.add_argument("--rules", default=str(ROOT / "rules.yaml"),
                        help="path to rules.yaml")
    args = parser.parse_args(argv)

    try:
        config = load_config(args.config)
    except ConfigError as exc:
        print(f"Config error: {exc}", file=sys.stderr)
        return 2

    ledger = Ledger(STATE_DIR / "ledger.json")

    try:
        if args.decline:
            return cmd_decline(ledger, args.decline)
        if args.status:
            return cmd_status(config, ledger)
        if args.push:
            return cmd_push(config, ledger, args.repo)
        rules = auditor.load_rules(args.rules)
        if args.apply:
            return cmd_apply(config, rules, ledger, args.repo)
        return cmd_dry_run(config, rules, ledger, args.repo)
    except (auditor.RulesError, LedgerError, ops.OpsError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
