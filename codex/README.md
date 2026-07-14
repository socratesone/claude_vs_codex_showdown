# Agent Run Ledger

Agent Run Ledger is a local-first command-line application for recording,
evaluating, comparing, and exporting runs from AI coding and research agents.
Data is stored in SQLite and remains on the local machine.

## Installation

The project requires Python 3.10 or newer and uses `uv` for reproducible
development environments.

```bash
uv sync --locked
uv run agent-ledger --help
```

The database defaults to
`${XDG_DATA_HOME:-~/.local/share}/agent-run-ledger/ledger.db`. Override it with
the global `--database` option or the `AGENT_LEDGER_DB` environment variable.

## Quick start

```bash
uv run agent-ledger --database ledger.db create \
  --project example \
  --agent-model gpt-5 \
  --task-type coding \
  --task "Implement the ledger"

uv run agent-ledger --database ledger.db update 1 \
  --input-tokens 1200 \
  --output-tokens 800 \
  --cost-usd 0.042500 \
  --friction 2

uv run agent-ledger --database ledger.db evaluate 1 \
  --evaluator human \
  --criterion correctness \
  --score 92

uv run agent-ledger --database ledger.db add-note 1 "Focused implementation"
uv run agent-ledger --database ledger.db add-error 1 "Initial packaging issue"
uv run agent-ledger --database ledger.db add-artifact 1 ./report.json
uv run agent-ledger --database ledger.db complete 1

uv run agent-ledger --database ledger.db list --project example
uv run agent-ledger --database ledger.db compare 1 2
uv run agent-ledger --database ledger.db stats --by model
uv run agent-ledger --database ledger.db export --format json --output runs.json
uv run agent-ledger --database ledger.db export --format csv --output csv-export
```

Run `uv run agent-ledger COMMAND --help` for all command options. Timestamps supplied
on the command line must be timezone-aware ISO 8601 values. Costs are manual
USD estimates with up to six fractional digits.

## Design

The pure domain and analysis code has no dependency on Click or SQLite. Use
cases depend on one domain-specific repository protocol. SQLite, terminal
reporting, and export formatting are independent adapters around that core.

The implementation deliberately avoids an ORM, dependency-injection container,
automatic pricing catalog, and migration framework. Schema version 1 is
bootstrapped directly and guarded with SQLite's `user_version`.

## Development

```bash
uv lock --check
uv sync --locked
uv run ruff format --check .
uv run ruff check .
uv run mypy src tests
uv run pytest --cov=agent_run_ledger --cov-branch \
  --cov-report=term-missing --cov-fail-under=90
uv build --clear
```

Tests use temporary file-backed databases and never write to the default user
ledger.
