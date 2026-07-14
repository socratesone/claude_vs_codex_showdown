# Agent Run Ledger

A local-first command-line ledger for recording, evaluating, and comparing runs
from AI coding or research agents: who ran what, how long it took, what it cost,
whether it succeeded, how painful it was, and how it scored under one or more
independent evaluations. Persistence is a single SQLite file; the runtime is
pure Python standard library.

## Setup

```sh
uv sync            # creates .venv and installs the package (editable) + dev deps
uv run pytest      # 269 tests
uv run agent-ledger --help
```

The ledger lives at `~/.agent-ledger/ledger.db` by default; override per
invocation with `--db PATH` (valid on every subcommand) or the
`AGENT_LEDGER_DB` environment variable. Flag beats environment beats default.

## Recording a run

```sh
agent-ledger create --project athena --agent claude-fable-5 \
    --task "refactor the exporter" --task-type refactor --input-tokens 120000
# Created run 1

agent-ledger note 1 "needed one manual restart"
agent-ledger error 1 "TypeError in exporter at step 4"
agent-ledger artifact 1 ./transcripts/run1.json
agent-ledger eval 1 --evaluator rubric-v2 --score 88 --criteria correctness
agent-ledger eval 1 --evaluator human --score 77

agent-ledger complete 1 --cost 0.85 --output-tokens 30000 --friction 2
# Run 1 marked succeeded (duration 12m 04s)
```

A run starts as `running`. `complete` and `fail` are shorthand for the general
form, `finish <id> --status {succeeded,failed,cancelled,incomplete}` —
`incomplete` is a *final* status meaning the run ended without completing its
task. Finishing an already-finished run is refused unless you pass `--force`.
Fields you did not know at creation time (tokens, cost, friction) can be given
at finish time or later via `update <id>`; `update` cannot change status —
that is what the finish commands are for.

## Inspecting

```sh
agent-ledger list --project athena --status failed --since 2026-07-01
agent-ledger show 1                # full detail incl. evaluations, notes, artifacts
agent-ledger compare 1 2           # diff = second run minus first
agent-ledger stats --by agent      # or --by project / task-type ('model' aliases 'agent')
agent-ledger export --format csv --project athena -o runs.csv
agent-ledger export --format json  # nested: evaluations, notes, artifacts included
```

`compare` marks each differing row with a `*` and shows signed deltas
(with percentages for unbounded metrics like cost, duration, and tokens).
Filters are shared by `list`, `stats`, and `export`: exact matches on
`--project/--agent/--status/--task-type`, plus a half-open time window
(`--since` inclusive, `--until` exclusive) and `--limit N` (the N most recent
matches — with `stats`, aggregation happens over those N runs).

## Semantics worth knowing

- **Evaluation score** is never stored on the run: it is the mean of the run's
  evaluation records, shown with the count (`82.5 (2)`). Group stats average
  per-run means, weighing each run equally. Multiple evaluators and criteria
  per run are expected; attach as many `eval` records as you like.
- **Friction** is 1 (smooth) to 5 (painful) — higher is worse.
- **Cost** is a decimal, stored exactly (never a float); JSON exports it as a
  string for the same reason. Units are yours to choose.
- **Timestamps** are ISO-8601 and stored in UTC. Date-only input means
  midnight UTC; input without an offset is assumed UTC; `Z` is accepted.
- **Exit codes**: 0 success · 1 domain error (message on stderr) · 2 usage error.

## Architecture

```
src/agent_ledger/
  domain/      pure rules: models + validation, filters, compare, stats
  storage/     SQLite schema + repository (the only SQL in the codebase)
  services.py  use-cases: load -> apply domain rule -> save
  reporting/   plain-text views (list, detail, compare, stats)
  exporting/   JSON (nested, lossless) and CSV (flat, one row per run)
  cli/         argparse wiring and exit-code mapping only
```

The domain layer imports neither `sqlite3` nor `argparse`; a subprocess test
(`tests/test_architecture.py`) enforces that rule. Filter semantics exist in
exactly one executable place (the repository's WHERE translation).

```sh
uv run pytest --cov=agent_ledger   # 100% statement coverage
```
