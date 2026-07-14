"""Entry point: resolve the database, dispatch to a handler, map errors to exit codes."""
from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Sequence

from agent_ledger import services
from agent_ledger.cli.parser import build_parser
from agent_ledger.domain.compare import compare_runs
from agent_ledger.domain.errors import LedgerError
from agent_ledger.domain.filters import RunFilter
from agent_ledger.domain.models import NoteKind, Status
from agent_ledger.domain.stats import aggregate
from agent_ledger.exporting.csv_export import export_csv
from agent_ledger.exporting.json_export import export_json
from agent_ledger.reporting.compare_view import render_comparison
from agent_ledger.reporting.formatting import format_duration
from agent_ledger.reporting.stats_view import render_stats
from agent_ledger.reporting.views import render_run_detail, render_run_list
from agent_ledger.storage.repository import SqliteRepository, connect

DEFAULT_DB = "~/.agent-ledger/ledger.db"

GROUP_KEY_BY_CHOICE = {"agent": "agent", "model": "agent", "project": "project", "task-type": "task_type"}

EXPORTERS = {"json": export_json, "csv": export_csv}


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    conn = connect(_resolve_db(args.db))
    try:
        _HANDLERS[args.command](SqliteRepository(conn), args)
        return 0
    except LedgerError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    finally:
        conn.close()


def entry() -> None:  # console-script target
    sys.exit(main())


def _resolve_db(flag: str | None) -> str:
    if flag:
        return flag
    env = os.environ.get("AGENT_LEDGER_DB", "").strip()
    if env:
        return env
    return str(Path(DEFAULT_DB).expanduser())


def _cmd_create(repo: SqliteRepository, args) -> None:
    run = services.create_run(
        repo,
        project=args.project,
        agent=args.agent,
        task=args.task,
        task_type=args.task_type,
        started_at=args.started_at,
        input_tokens=args.input_tokens,
        output_tokens=args.output_tokens,
        cost=args.cost,
        friction=args.friction,
    )
    print(f"Created run {run.id}")


def _cmd_update(repo: SqliteRepository, args) -> None:
    provided = {
        name: getattr(args, name)
        for name in services.UPDATABLE_FIELDS
        if getattr(args, name) is not None
    }
    services.update_run(repo, args.run_id, **provided)
    print(f"Updated run {args.run_id}")


def _cmd_complete(repo: SqliteRepository, args) -> None:
    _finish(repo, args, Status.SUCCEEDED)


def _cmd_fail(repo: SqliteRepository, args) -> None:
    _finish(repo, args, Status.FAILED, error=args.error)


def _cmd_finish(repo: SqliteRepository, args) -> None:
    _finish(repo, args, Status(args.status))


def _finish(repo: SqliteRepository, args, status: Status, *, error: str | None = None) -> None:
    run = services.finish_run(
        repo,
        args.run_id,
        status,
        completed_at=args.completed_at,
        force=args.force,
        input_tokens=args.input_tokens,
        output_tokens=args.output_tokens,
        cost=args.cost,
        friction=args.friction,
        error=error,
    )
    print(f"Run {run.id} marked {run.status.value} (duration {format_duration(run.duration)})")


def _cmd_eval(repo: SqliteRepository, args) -> None:
    evaluation = services.add_evaluation(
        repo,
        args.run_id,
        evaluator=args.evaluator,
        score=args.score,
        criteria=args.criteria,
        notes=args.notes,
    )
    print(f"Added evaluation {evaluation.id} to run {args.run_id} (score {evaluation.score})")


def _cmd_note(repo: SqliteRepository, args) -> None:
    services.add_note(repo, args.run_id, args.text)
    print(f"Added note to run {args.run_id}")


def _cmd_error(repo: SqliteRepository, args) -> None:
    services.add_note(repo, args.run_id, args.text, kind=NoteKind.ERROR)
    print(f"Added error to run {args.run_id}")


def _cmd_artifact(repo: SqliteRepository, args) -> None:
    services.add_artifact(repo, args.run_id, args.path)
    print(f"Added artifact to run {args.run_id}")


def _cmd_show(repo: SqliteRepository, args) -> None:
    print(render_run_detail(services.get_bundle(repo, args.run_id)))


def _cmd_list(repo: SqliteRepository, args) -> None:
    print(render_run_list(services.list_bundles(repo, _filter_from(args))))


def _cmd_compare(repo: SqliteRepository, args) -> None:
    comparison = compare_runs(
        services.get_bundle(repo, args.run_a), services.get_bundle(repo, args.run_b)
    )
    print(render_comparison(comparison))


def _cmd_stats(repo: SqliteRepository, args) -> None:
    bundles = services.list_bundles(repo, _filter_from(args))
    print(render_stats(aggregate(bundles, GROUP_KEY_BY_CHOICE[args.by])))


def _cmd_export(repo: SqliteRepository, args) -> None:
    bundles = services.list_bundles(repo, _filter_from(args))
    text = EXPORTERS[args.format](bundles)
    if not text.endswith("\n"):
        text += "\n"
    if args.output:
        Path(args.output).write_text(text, encoding="utf-8")
        print(f"Exported {len(bundles)} run(s) to {args.output}")
    else:
        sys.stdout.write(text)


def _filter_from(args) -> RunFilter:
    return RunFilter(
        project=args.project,
        agent=args.agent,
        status=args.status,
        task_type=args.task_type,
        since=args.since,
        until=args.until,
        limit=args.limit,
    )


_HANDLERS = {
    "create": _cmd_create,
    "update": _cmd_update,
    "complete": _cmd_complete,
    "fail": _cmd_fail,
    "finish": _cmd_finish,
    "eval": _cmd_eval,
    "note": _cmd_note,
    "error": _cmd_error,
    "artifact": _cmd_artifact,
    "list": _cmd_list,
    "show": _cmd_show,
    "compare": _cmd_compare,
    "stats": _cmd_stats,
    "export": _cmd_export,
}
