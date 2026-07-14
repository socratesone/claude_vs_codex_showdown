"""argparse construction and type converters: syntax only, no business rules."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

from agent_ledger.domain.models import FINISHED_STATUSES, Status

STATUS_CHOICES = sorted(status.value for status in Status)
FINISH_CHOICES = sorted(status.value for status in FINISHED_STATUSES)
GROUP_CHOICES = ("agent", "model", "project", "task-type")

DATETIME_HELP = (
    "Datetimes are ISO-8601 (e.g. 2026-07-01T12:00:00Z). "
    "A bare date means midnight UTC; a value without an offset is assumed UTC."
)


def parse_datetime(text: str) -> datetime:
    normalized = text.strip()
    if normalized.endswith(("Z", "z")):  # Python 3.10 fromisoformat cannot parse a Z suffix
        normalized = normalized[:-1] + "+00:00"
    try:
        value = datetime.fromisoformat(normalized)
    except ValueError:
        raise argparse.ArgumentTypeError(f"not an ISO-8601 datetime: {text!r}") from None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def parse_money(text: str) -> Decimal:
    try:
        return Decimal(text.strip())
    except InvalidOperation:
        raise argparse.ArgumentTypeError(f"not a decimal amount: {text!r}") from None


def build_parser() -> argparse.ArgumentParser:
    db_parent = argparse.ArgumentParser(add_help=False)
    db_parent.add_argument(
        "--db",
        metavar="PATH",
        help="ledger database file (default: $AGENT_LEDGER_DB or ~/.agent-ledger/ledger.db)",
    )
    parser = argparse.ArgumentParser(
        prog="agent-ledger",
        description="Local-first ledger for recording, evaluating, and comparing AI agent runs.",
        epilog=DATETIME_HELP,
    )
    subparsers = parser.add_subparsers(dest="command", required=True, metavar="command")
    _add_create(subparsers, db_parent)
    _add_update(subparsers, db_parent)
    _add_finish_family(subparsers, db_parent)
    _add_eval(subparsers, db_parent)
    _add_annotations(subparsers, db_parent)
    _add_list(subparsers, db_parent)
    _add_show(subparsers, db_parent)
    _add_compare(subparsers, db_parent)
    _add_stats(subparsers, db_parent)
    _add_export(subparsers, db_parent)
    return parser


def _add_create(subparsers, db_parent) -> None:
    p = subparsers.add_parser(
        "create", parents=[db_parent], help="record a new run (status: running)"
    )
    p.add_argument("--project", required=True)
    p.add_argument("--agent", required=True, help="agent or model name")
    p.add_argument("--task", required=True, help="free-text task description")
    p.add_argument("--task-type", help="optional category for stats grouping (e.g. refactor)")
    p.add_argument("--started-at", type=parse_datetime, help="default: now")
    _add_metric_args(p)


def _add_update(subparsers, db_parent) -> None:
    p = subparsers.add_parser(
        "update", parents=[db_parent], help="update recorded fields on a run"
    )
    p.add_argument("run_id", type=int)
    p.add_argument("--project")
    p.add_argument("--agent")
    p.add_argument("--task")
    p.add_argument("--task-type", help='category label; pass "" to clear it')
    p.add_argument("--started-at", type=parse_datetime)
    _add_metric_args(p)


def _add_finish_family(subparsers, db_parent) -> None:
    complete = subparsers.add_parser(
        "complete", parents=[db_parent], help="mark a run succeeded"
    )
    _add_finish_args(complete)
    fail = subparsers.add_parser("fail", parents=[db_parent], help="mark a run failed")
    _add_finish_args(fail)
    fail.add_argument("--error", help="also record an error note")
    finish = subparsers.add_parser(
        "finish", parents=[db_parent], help="finish a run with an explicit final status"
    )
    finish.add_argument(
        "--status",
        required=True,
        choices=FINISH_CHOICES,
        help="'incomplete' means the run ended without completing its task",
    )
    _add_finish_args(finish)


def _add_finish_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("run_id", type=int)
    p.add_argument("--completed-at", type=parse_datetime, help="default: now")
    p.add_argument("--force", action="store_true", help="overwrite an already-finished run")
    _add_metric_args(p)


def _add_eval(subparsers, db_parent) -> None:
    p = subparsers.add_parser(
        "eval", parents=[db_parent], help="attach an evaluation record to a run"
    )
    p.add_argument("run_id", type=int)
    p.add_argument("--evaluator", required=True, help="who or what evaluated (person, rubric, model)")
    p.add_argument("--score", required=True, type=int, help="0-100")
    p.add_argument("--criteria", help="what was evaluated (e.g. correctness, speed)")
    p.add_argument("--notes")


def _add_annotations(subparsers, db_parent) -> None:
    note = subparsers.add_parser("note", parents=[db_parent], help="attach a note to a run")
    note.add_argument("run_id", type=int)
    note.add_argument("text")
    error = subparsers.add_parser(
        "error", parents=[db_parent], help="attach an error note to a run"
    )
    error.add_argument("run_id", type=int)
    error.add_argument("text")
    artifact = subparsers.add_parser(
        "artifact", parents=[db_parent], help="link an artifact path to a run"
    )
    artifact.add_argument("run_id", type=int)
    artifact.add_argument("path", help="stored verbatim; existence is not checked")


def _add_list(subparsers, db_parent) -> None:
    p = subparsers.add_parser("list", parents=[db_parent], help="list runs, newest first")
    add_filter_args(p)


def _add_show(subparsers, db_parent) -> None:
    p = subparsers.add_parser(
        "show", parents=[db_parent], help="show one run with evaluations, notes, artifacts"
    )
    p.add_argument("run_id", type=int)


def _add_compare(subparsers, db_parent) -> None:
    p = subparsers.add_parser(
        "compare", parents=[db_parent], help="compare two runs (diff = second - first)"
    )
    p.add_argument("run_a", type=int)
    p.add_argument("run_b", type=int)


def _add_stats(subparsers, db_parent) -> None:
    p = subparsers.add_parser(
        "stats", parents=[db_parent], help="aggregate statistics over matching runs"
    )
    p.add_argument(
        "--by",
        required=True,
        choices=GROUP_CHOICES,
        help="group key ('model' is an alias for 'agent')",
    )
    add_filter_args(p)


def _add_export(subparsers, db_parent) -> None:
    p = subparsers.add_parser("export", parents=[db_parent], help="export matching runs")
    p.add_argument("--format", required=True, choices=("json", "csv"))
    p.add_argument("-o", "--output", metavar="FILE", help="write to FILE instead of stdout")
    add_filter_args(p)


def _add_metric_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--input-tokens", type=int)
    p.add_argument("--output-tokens", type=int)
    p.add_argument("--cost", type=parse_money, help="estimated cost (decimal)")
    p.add_argument("--friction", type=int, help="user friction 1 (smooth) to 5 (painful)")


def add_filter_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--project")
    p.add_argument("--agent")
    p.add_argument("--status", choices=STATUS_CHOICES)
    p.add_argument("--task-type")
    p.add_argument("--since", type=parse_datetime, help="started at or after (inclusive)")
    p.add_argument("--until", type=parse_datetime, help="started before (exclusive)")
    p.add_argument("--limit", type=int, help="keep only the N most recent matches")
