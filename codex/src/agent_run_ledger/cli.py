"""Click command-line adapter for the Agent Run Ledger."""

from __future__ import annotations

import os
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import TypeVar, cast

import click

from agent_run_ledger.analysis import GroupBy
from agent_run_ledger.domain import (
    UNSET,
    EntryKind,
    LedgerError,
    RunFilter,
    RunPatch,
    RunStatus,
    Unset,
    parse_timestamp,
    usd_to_micros,
    utc_now,
)
from agent_run_ledger.exporting import write_csv_directory, write_json, write_json_file
from agent_run_ledger.reporting import render_comparison, render_runs, render_statistics
from agent_run_ledger.sqlite_repository import SQLiteRunRepository
from agent_run_ledger.use_cases import (
    add_artifact,
    add_entry,
    add_evaluation,
    compare,
    create_run,
    list_runs,
    statistics,
    transition_run,
    update_run,
)


class TimestampType(click.ParamType[datetime]):
    name = "timestamp"

    def convert(
        self,
        value: object,
        param: click.Parameter | None,
        ctx: click.Context | None,
    ) -> datetime:
        if value is None:
            self.fail("timestamp cannot be null", param, ctx)
        if isinstance(value, datetime):
            return value
        try:
            return parse_timestamp(str(value))
        except LedgerError as error:
            self.fail(str(error), param, ctx)


class CostType(click.ParamType[int]):
    name = "usd"

    def convert(
        self,
        value: object,
        param: click.Parameter | None,
        ctx: click.Context | None,
    ) -> int:
        if value is None:
            self.fail("cost cannot be null", param, ctx)
        try:
            return usd_to_micros(Decimal(str(value)))
        except (LedgerError, ArithmeticError) as error:
            self.fail(str(error), param, ctx)


TIMESTAMP = TimestampType()
COST = CostType()
NONNEGATIVE_INT = click.IntRange(min=0)
FRICTION = click.IntRange(min=1, max=5)
EVALUATION_SCORE = click.IntRange(min=0, max=100)
STATUS_CHOICE = click.Choice([status.value for status in RunStatus], case_sensitive=True)
GROUP_CHOICE = click.Choice([group.value for group in GroupBy], case_sensitive=True)


@dataclass(frozen=True)
class AppContext:
    repository: SQLiteRunRepository


@contextmanager
def _expected_errors() -> Iterator[None]:
    try:
        yield
    except (LedgerError, OSError) as error:
        raise click.ClickException(str(error)) from error


def _database_path(explicit: Path | None) -> Path:
    if explicit is not None:
        return explicit.expanduser()
    environment_path = os.environ.get("AGENT_LEDGER_DB")
    if environment_path:
        return Path(environment_path).expanduser()
    data_home = os.environ.get("XDG_DATA_HOME")
    base = Path(data_home).expanduser() if data_home else Path.home() / ".local" / "share"
    return base / "agent-run-ledger" / "ledger.db"


@click.group()
@click.option(
    "--database",
    type=click.Path(path_type=Path, dir_okay=False),
    default=None,
    help="SQLite database path (overrides AGENT_LEDGER_DB).",
)
@click.pass_context
def cli(context: click.Context, database: Path | None) -> None:
    """Record, evaluate, compare, and export AI agent runs."""
    with _expected_errors():
        context.obj = AppContext(SQLiteRunRepository(_database_path(database)))


def _app(context: click.Context) -> AppContext:
    app = context.find_object(AppContext)
    if app is None:
        raise click.ClickException("application context is unavailable")
    return app


@cli.command("create")
@click.option("--project", required=True, help="Project name.")
@click.option("--agent-model", "model", required=True, help="Agent or model name.")
@click.option("--task-type", required=True, help="Free-form task category.")
@click.option("--task", required=True, help="Task description.")
@click.option("--started-at", type=TIMESTAMP, default=None)
@click.option("--input-tokens", type=NONNEGATIVE_INT, default=None)
@click.option("--output-tokens", type=NONNEGATIVE_INT, default=None)
@click.option("--cost-usd", "cost_micros", type=COST, default=None)
@click.option("--friction", "friction_score", type=FRICTION, default=None)
@click.pass_context
def create_command(
    context: click.Context,
    project: str,
    model: str,
    task_type: str,
    task: str,
    started_at: datetime | None,
    input_tokens: int | None,
    output_tokens: int | None,
    cost_micros: int | None,
    friction_score: int | None,
) -> None:
    """Create a new incomplete run."""
    with _expected_errors():
        run = create_run(
            _app(context).repository,
            project=project,
            model=model,
            task_type=task_type,
            task=task,
            started_at=started_at,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost_micros=cost_micros,
            friction_score=friction_score,
        )
        click.echo(f"Created run {run.id}")


Value = TypeVar("Value")


def _nullable_patch(value: Value | None, clear: bool, option_name: str) -> Value | None | Unset:
    if value is not None and clear:
        raise click.UsageError(f"{option_name} and its clear flag cannot be used together")
    if clear:
        return None
    return UNSET if value is None else value


def _required_patch(value: Value | None) -> Value | Unset:
    return UNSET if value is None else value


@cli.command("update")
@click.argument("run_id", type=click.IntRange(min=1))
@click.option("--project", default=None)
@click.option("--agent-model", "model", default=None)
@click.option("--task-type", default=None)
@click.option("--task", default=None)
@click.option("--started-at", type=TIMESTAMP, default=None)
@click.option("--completed-at", type=TIMESTAMP, default=None)
@click.option("--input-tokens", type=NONNEGATIVE_INT, default=None)
@click.option("--clear-input-tokens", is_flag=True)
@click.option("--output-tokens", type=NONNEGATIVE_INT, default=None)
@click.option("--clear-output-tokens", is_flag=True)
@click.option("--cost-usd", "cost_micros", type=COST, default=None)
@click.option("--clear-cost", is_flag=True)
@click.option("--friction", "friction_score", type=FRICTION, default=None)
@click.option("--clear-friction", is_flag=True)
@click.pass_context
def update_command(
    context: click.Context,
    run_id: int,
    project: str | None,
    model: str | None,
    task_type: str | None,
    task: str | None,
    started_at: datetime | None,
    completed_at: datetime | None,
    input_tokens: int | None,
    clear_input_tokens: bool,
    output_tokens: int | None,
    clear_output_tokens: bool,
    cost_micros: int | None,
    clear_cost: bool,
    friction_score: int | None,
    clear_friction: bool,
) -> None:
    """Patch mutable run metadata and telemetry."""
    patch = RunPatch(
        project=_required_patch(project),
        model=_required_patch(model),
        task_type=_required_patch(task_type),
        task=_required_patch(task),
        started_at=_required_patch(started_at),
        completed_at=_required_patch(completed_at),
        input_tokens=_nullable_patch(input_tokens, clear_input_tokens, "--input-tokens"),
        output_tokens=_nullable_patch(output_tokens, clear_output_tokens, "--output-tokens"),
        cost_micros=_nullable_patch(cost_micros, clear_cost, "--cost-usd"),
        friction_score=_nullable_patch(friction_score, clear_friction, "--friction"),
    )
    with _expected_errors():
        updated = update_run(_app(context).repository, run_id, patch)
        click.echo(f"Updated run {updated.id}")


def _transition(
    context: click.Context,
    run_id: int,
    status: RunStatus,
    completed_at: datetime | None,
) -> None:
    with _expected_errors():
        run = transition_run(
            _app(context).repository,
            run_id,
            status,
            completed_at=completed_at,
        )
        click.echo(f"Run {run.id} is {run.status.value}")


@cli.command("complete")
@click.argument("run_id", type=click.IntRange(min=1))
@click.option("--at", "completed_at", type=TIMESTAMP, default=None)
@click.pass_context
def complete_command(context: click.Context, run_id: int, completed_at: datetime | None) -> None:
    """Mark an incomplete run as succeeded."""
    _transition(context, run_id, RunStatus.SUCCEEDED, completed_at)


@cli.command("fail")
@click.argument("run_id", type=click.IntRange(min=1))
@click.option("--at", "completed_at", type=TIMESTAMP, default=None)
@click.pass_context
def fail_command(context: click.Context, run_id: int, completed_at: datetime | None) -> None:
    """Mark an incomplete run as failed."""
    _transition(context, run_id, RunStatus.FAILED, completed_at)


@cli.command("cancel")
@click.argument("run_id", type=click.IntRange(min=1))
@click.option("--at", "completed_at", type=TIMESTAMP, default=None)
@click.pass_context
def cancel_command(context: click.Context, run_id: int, completed_at: datetime | None) -> None:
    """Mark an incomplete run as cancelled."""
    _transition(context, run_id, RunStatus.CANCELLED, completed_at)


@cli.command("evaluate")
@click.argument("run_id", type=click.IntRange(min=1))
@click.option("--evaluator", required=True)
@click.option("--criterion", required=True)
@click.option("--score", type=EVALUATION_SCORE, required=True)
@click.option("--notes", default=None)
@click.pass_context
def evaluate_command(
    context: click.Context,
    run_id: int,
    evaluator: str,
    criterion: str,
    score: int,
    notes: str | None,
) -> None:
    """Attach an independent evaluation record."""
    with _expected_errors():
        evaluation = add_evaluation(
            _app(context).repository,
            run_id,
            evaluator=evaluator,
            criterion=criterion,
            score=score,
            notes=notes,
        )
        click.echo(f"Added evaluation {evaluation.id} to run {run_id}")


def _add_entry_command(context: click.Context, run_id: int, kind: EntryKind, text: str) -> None:
    with _expected_errors():
        entry = add_entry(_app(context).repository, run_id, kind=kind, text=text)
        click.echo(f"Added {kind.value} {entry.id} to run {run_id}")


@cli.command("add-note")
@click.argument("run_id", type=click.IntRange(min=1))
@click.argument("text")
@click.pass_context
def add_note_command(context: click.Context, run_id: int, text: str) -> None:
    """Append a note to a run."""
    _add_entry_command(context, run_id, EntryKind.NOTE, text)


@cli.command("add-error")
@click.argument("run_id", type=click.IntRange(min=1))
@click.argument("text")
@click.pass_context
def add_error_command(context: click.Context, run_id: int, text: str) -> None:
    """Append an error to a run."""
    _add_entry_command(context, run_id, EntryKind.ERROR, text)


@cli.command("add-artifact")
@click.argument("run_id", type=click.IntRange(min=1))
@click.argument("path", type=click.Path(path_type=Path))
@click.pass_context
def add_artifact_command(context: click.Context, run_id: int, path: Path) -> None:
    """Attach an absolute artifact path without requiring it to exist."""
    with _expected_errors():
        artifact = add_artifact(_app(context).repository, run_id, path)
        click.echo(f"Added artifact {artifact.id} to run {run_id}")


def _make_filter(
    *,
    project: str | None,
    model: str | None,
    task_type: str | None,
    status: str | None,
    started_from: datetime | None,
    started_to: datetime | None,
    min_evaluation: float | None,
    max_friction: int | None,
) -> RunFilter:
    return RunFilter(
        project=project,
        model=model,
        task_type=task_type,
        status=RunStatus(status) if status is not None else None,
        started_from=started_from,
        started_to=started_to,
        min_evaluation=min_evaluation,
        max_friction=max_friction,
    )


CommandFunction = TypeVar("CommandFunction", bound=Callable[..., object])


def _filter_options(function: CommandFunction) -> CommandFunction:
    decorators = (
        click.option("--max-friction", type=FRICTION, default=None),
        click.option("--min-evaluation", type=click.FloatRange(min=0, max=100), default=None),
        click.option("--started-to", type=TIMESTAMP, default=None),
        click.option("--started-from", type=TIMESTAMP, default=None),
        click.option("--status", type=STATUS_CHOICE, default=None),
        click.option("--task-type", default=None),
        click.option("--agent-model", "model", default=None),
        click.option("--project", default=None),
    )
    decorated: Callable[..., object] = function
    for decorator in decorators:
        decorated = decorator(decorated)
    return cast(CommandFunction, decorated)


@cli.command("list")
@_filter_options
@click.pass_context
def list_command(
    context: click.Context,
    project: str | None,
    model: str | None,
    task_type: str | None,
    status: str | None,
    started_from: datetime | None,
    started_to: datetime | None,
    min_evaluation: float | None,
    max_friction: int | None,
) -> None:
    """List runs matching all supplied filters."""
    with _expected_errors():
        runs = list_runs(
            _app(context).repository,
            _make_filter(
                project=project,
                model=model,
                task_type=task_type,
                status=status,
                started_from=started_from,
                started_to=started_to,
                min_evaluation=min_evaluation,
                max_friction=max_friction,
            ),
        )
        click.echo(render_runs(runs))


@cli.command("compare")
@click.argument("run_a_id", type=click.IntRange(min=1))
@click.argument("run_b_id", type=click.IntRange(min=1))
@click.pass_context
def compare_command(context: click.Context, run_a_id: int, run_b_id: int) -> None:
    """Compare two persisted runs using signed B-minus-A deltas."""
    with _expected_errors():
        comparison = compare(_app(context).repository, run_a_id, run_b_id)
        click.echo(render_comparison(comparison))


@cli.command("stats")
@click.option("--by", "group_by", type=GROUP_CHOICE, required=True)
@_filter_options
@click.pass_context
def stats_command(
    context: click.Context,
    group_by: str,
    project: str | None,
    model: str | None,
    task_type: str | None,
    status: str | None,
    started_from: datetime | None,
    started_to: datetime | None,
    min_evaluation: float | None,
    max_friction: int | None,
) -> None:
    """Show aggregate statistics grouped by model, project, or task type."""
    with _expected_errors():
        groups = statistics(
            _app(context).repository,
            _make_filter(
                project=project,
                model=model,
                task_type=task_type,
                status=status,
                started_from=started_from,
                started_to=started_to,
                min_evaluation=min_evaluation,
                max_friction=max_friction,
            ),
            GroupBy(group_by),
        )
        click.echo(render_statistics(groups))


@cli.command("export")
@click.option("--format", "export_format", type=click.Choice(["json", "csv"]), required=True)
@click.option("--output", type=click.Path(path_type=Path), default=None)
@_filter_options
@click.pass_context
def export_command(
    context: click.Context,
    export_format: str,
    output: Path | None,
    project: str | None,
    model: str | None,
    task_type: str | None,
    status: str | None,
    started_from: datetime | None,
    started_to: datetime | None,
    min_evaluation: float | None,
    max_friction: int | None,
) -> None:
    """Export filtered runs as nested JSON or normalized CSV files."""
    if export_format == "csv" and output is None:
        raise click.UsageError("--output DIRECTORY is required for CSV export")
    with _expected_errors():
        runs = list_runs(
            _app(context).repository,
            _make_filter(
                project=project,
                model=model,
                task_type=task_type,
                status=status,
                started_from=started_from,
                started_to=started_to,
                min_evaluation=min_evaluation,
                max_friction=max_friction,
            ),
        )
        if export_format == "json":
            if output is None:
                write_json(click.get_text_stream("stdout"), runs, utc_now())
            else:
                write_json_file(output, runs, utc_now())
        else:
            if output is None:  # Defensive narrowing after the usage check.
                raise click.UsageError("--output DIRECTORY is required for CSV export")
            write_csv_directory(output, runs)
