# github-portfolio-agent

A weekly agent that audits my public portfolio repositories and applies at most one small, test-verified, honestly-labelled improvement per repo — never a vanity commit.

## Honesty principles

This agent is built around "real improvement only":

- **No fake activity.** Every commit contains a semantic change traceable to a
  specific audit finding. There is no green-square gaming, no timestamp
  shuffling, no whitespace churn. An empty diff is refused outright.
- **AI-transparent commits.** Every commit the agent makes carries a
  `Co-Authored-By: Claude <noreply@anthropic.com>` trailer and cites its
  finding ID, so anyone reading the history can see exactly which changes
  were agent-made.
- **No history rewriting.** The agent only appends commits to `main`. It never
  amends, rebases, force-pushes, or otherwise edits history.
- **Code is never templated.** Documentation fallbacks are deterministic
  templates, but code and test changes are only ever made with LLM judgment
  behind test gates — and are skipped entirely when the LLM is unavailable.
- **A human holds the push button.** `--apply` commits locally only. Nothing
  reaches GitHub until an explicit `--push` (unless `autopush` is opted into).

## Architecture

Deterministic Python skeleton; the LLM (headless `claude -p`) is used only at
the judgment stages marked with `*`, each behind hard gates and each with a
deterministic fallback or a refusal to act.

```
run_weekly_portfolio_agent.py          CLI + orchestration
  |
  |  src/portfolio_agent/
  |
  +-- config.py         load + validate config.yaml (repos, caps, model)
  +-- scanner.py        read-only inventory per repo (files, README, git state)
  +-- auditor.py        rule-based audit (rules.yaml) -> findings with stable IDs
  +-- strategist.py  *  pick ONE finding per repo by hiring impact
  |                     (claude -p JSON, deterministic priority fallback)
  +-- improvers/
  |     +-- docs.py            *  docs / changelog / screenshots / examples
  |     |                         (templated fallback for docs + changelog)
  |     +-- code_quality.py    *  LLM-only; skipped without LLM
  |     +-- tests_improver.py  *  LLM-only; skipped without LLM
  +-- gates.py          baseline tests, post-change tests, secret scan,
  |                     diff caps, protected paths, empty-diff refusal
  +-- ops.py            git plumbing (local commits, push) + gh roadmap issue
  +-- ledger.py         state/ledger.json: finding lifecycle, declines forever
  +-- claude_client.py  subprocess wrapper for claude -p; any failure ->
  |                     graceful fallback
  +-- report.py         markdown + jsonl run reports, stdout plan table
```

Weekly flow: `scan -> audit -> select -> improve -> gate -> commit (local) -> push (manual)`.

## Quickstart

```bash
git clone https://github.com/Nathaniel-Gate/github-portfolio-agent.git
cd github-portfolio-agent
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt

# Edit config.yaml: your repos, their real test commands, allowed types.

.venv/bin/python run_weekly_portfolio_agent.py            # dry run (default)
```

Requires Python 3.10+ (developed on 3.14), git, and optionally the
[Claude Code CLI](https://docs.anthropic.com/en/docs/claude-code) (`claude`)
and GitHub CLI (`gh`). Without `claude`, the agent still runs end to end using
deterministic fallbacks for docs-type improvements and skips code changes.

## The weekly command

```bash
.venv/bin/python run_weekly_portfolio_agent.py --apply    # improve + commit locally
.venv/bin/python run_weekly_portfolio_agent.py --status   # review what it did
.venv/bin/python run_weekly_portfolio_agent.py --push     # publish + sync roadmap issues
```

All modes:

| Command | Effect |
|---|---|
| *(no flag)* / `--dry-run` | Full scan, audit and plan. Prints a plan table, writes a markdown report. Zero writes to any repo. |
| `--apply` | Per repo: apply at most ONE improvement, run that repo's tests, gate the diff, commit locally on `main`. Never pushes. |
| `--push` | List repos with unpushed agent commits, push them, and sync each repo's rolling "Portfolio roadmap" issue. |
| `--repo NAME` | Limit any mode to one repo. |
| `--decline FINDING_ID` | Permanently veto a suggestion; it is never proposed again. |
| `--status` | Show the finding ledger and unpushed commits. |

An example real dry-run report is in
[`examples/example_dry_run_report.md`](examples/example_dry_run_report.md).

## Configuration reference (`config.yaml`)

| Key | Default | Meaning |
|---|---|---|
| `repos[].name` | — | Repo name (used in reports, ledger, `--repo`). |
| `repos[].path` | — | Absolute path to the local clone. |
| `repos[].test_command` | — | Shell command run from the repo root, or `null`. A `null` test command restricts the repo to docs-type improvements. |
| `repos[].allowed_improvement_types` | docs-only set | Subset of `docs`, `changelog`, `screenshot_instructions`, `example`, `test`, `code_quality`. |
| `caps.max_diff_lines` | `400` | Maximum changed lines per improvement. |
| `caps.max_files` | `10` | Maximum changed files per improvement. |
| `model` | `claude-sonnet-5` | Model for headless `claude -p` calls. |
| `autopush` | `false` | Let `--apply` push and sync the roadmap issue in the same run. |
| `protected_paths` | `.env*`, `data/`, `*.pem`, `credentials*`, `.git/` | Globs no change may ever touch. |
| `claude_timeout_seconds` | `300` | Hard timeout per `claude -p` invocation. |

Audit rules live in `rules.yaml` (severity, improvement type, and the
hiring-impact rationale shown in reports).

## Safety gates

Every applied change must pass all of these, or the working tree is reverted
exactly to its pre-run state:

| Gate | Rule |
|---|---|
| Clean tree | A dirty working tree skips the repo entirely (with a warning). |
| Baseline tests | The repo's tests must be green BEFORE any change; a red baseline skips the repo. |
| Post-change tests | The repo's tests must be green AFTER the change. |
| Secret scan | The staged diff is scanned against generic credential/PII shapes (API keys, tokens, private-key blocks, email addresses, phone numbers) plus your private blocklist; any hit aborts. |
| Diff caps | At most `max_diff_lines` changed lines and `max_files` changed files. |
| Protected paths | No change may touch `.env*`, `data/`, `*.pem`, `credentials*`, `.git/`, or anything else in `protected_paths`. |
| Non-empty diff | An empty diff is never committed. |
| Finding reference | Ops refuses any commit whose message does not cite a finding ID and carry the AI transparency trailer. |

### Private secret patterns

Generic credential shapes ship in `gates.py`. Identifiers specific to you —
your name, client names, personal phone numbers, private path fragments —
belong in `state/private_patterns.txt`, which is loaded at runtime and is
gitignored, so it never ships. One Python regex per line, `#` comments
allowed, matched case-insensitively; a hit is reported only by line number
(`private_lineN`), never by the pattern text. See
[`examples/private_patterns.example.txt`](examples/private_patterns.example.txt)
for the format — copy it to `state/private_patterns.txt` and add your own
identifiers; this file never ships. If the file is absent the generic
patterns still apply.

## Scheduling

Weekly via cron (dry run Monday morning, review, then apply by hand):

```cron
0 8 * * 1 cd $HOME/Projects/github-portfolio/github-portfolio-agent && .venv/bin/python run_weekly_portfolio_agent.py --apply >> logs/cron.log 2>&1
```

Alternative: a Claude Code scheduled routine. In Claude Code, ask to
"schedule a weekly routine" that runs:

```
cd ~/Projects/github-portfolio/github-portfolio-agent && .venv/bin/python run_weekly_portfolio_agent.py --apply && .venv/bin/python run_weekly_portfolio_agent.py --status
```

and reports the plan table back to you. Note: when this agent runs from
inside a Claude Code session, the nested `claude` CLI may be unavailable; the
agent detects any failure and degrades to its deterministic fallbacks. Normal
unattended use is from a regular shell or cron.

## Rollback

The agent only ever adds local commits on `main` and never pushes on its own,
so undoing everything it did locally in a target repo is one command:

```bash
git reset --hard origin/main
```

For a single unwanted commit that has not been pushed:
`git reset --hard HEAD~1`. If something bad was already pushed, prefer
`git revert <sha>` — this agent never rewrites published history, and neither
should its rollback.

## Development

```bash
.venv/bin/python -m pytest -q     # 117 tests
```

`state/` (ledger) and `logs/` (run reports) are local-only and gitignored.

## License

MIT — see [LICENSE](LICENSE).
