"""Text views for run lists and single-run detail."""
from __future__ import annotations

from agent_ledger.domain.models import Evaluation, Note, RunBundle
from agent_ledger.domain.stats import eval_average
from agent_ledger.reporting.formatting import (
    DASH,
    format_cost,
    format_count,
    format_datetime,
    format_duration,
    or_dash,
)
from agent_ledger.reporting.tables import render_table

LIST_HEADERS = ["ID", "PROJECT", "AGENT", "STATUS", "STARTED", "DURATION", "COST", "EVAL", "FRIC", "TASK"]
LIST_ALIGNS = "rllllrrrrl"
TASK_PREVIEW_LIMIT = 40


def render_run_list(bundles: list[RunBundle]) -> str:
    if not bundles:
        return "No runs match."
    return render_table(LIST_HEADERS, [_list_row(b) for b in bundles], aligns=LIST_ALIGNS)


def _list_row(bundle: RunBundle) -> list[str]:
    run = bundle.run
    return [
        str(run.id),
        run.project,
        run.agent,
        run.status.value,
        format_datetime(run.started_at),
        or_dash(run.duration, format_duration),
        or_dash(run.cost, format_cost),
        _eval_cell(bundle),
        or_dash(run.friction, str),
        _truncate(run.task, TASK_PREVIEW_LIMIT),
    ]


def render_run_detail(bundle: RunBundle) -> str:
    run = bundle.run
    lines = [
        f"Run {run.id}: {run.status.value}",
        _field("project", run.project),
        _field("agent", run.agent),
        _field("task", run.task),
        _field("task type", run.task_type or DASH),
        _field("started", f"{format_datetime(run.started_at)} UTC"),
        _field("completed", or_dash(run.completed_at, lambda v: f"{format_datetime(v)} UTC")),
        _field("duration", or_dash(run.duration, format_duration)),
        _field("input tokens", or_dash(run.input_tokens, format_count)),
        _field("output tokens", or_dash(run.output_tokens, format_count)),
        _field("cost", or_dash(run.cost, format_cost)),
        _field("friction", or_dash(run.friction, str)),
        _field("eval score", _eval_cell(bundle)),
    ]
    lines += _section("Evaluations", [_evaluation_line(e) for e in bundle.evaluations])
    lines += _section("Notes", [_note_line(n) for n in bundle.notes])
    lines += _section("Artifacts", [a.path for a in bundle.artifacts])
    return "\n".join(lines)


def _field(label: str, value: str) -> str:
    return f"  {label + ':':<15}{value}"


def _section(title: str, lines: list[str]) -> list[str]:
    return ["", f"{title} ({len(lines)}):"] + [f"  {line}" for line in lines]


def _evaluation_line(evaluation: Evaluation) -> str:
    line = f"{evaluation.score} by {evaluation.evaluator}"
    if evaluation.criteria:
        line += f" ({evaluation.criteria})"
    if evaluation.notes:
        line += f" — {evaluation.notes}"
    return line


def _note_line(note: Note) -> str:
    return f"[{note.kind.value}] {format_datetime(note.created_at)}  {note.text}"


def _eval_cell(bundle: RunBundle) -> str:
    average = eval_average(bundle.evaluations)
    if average is None:
        return DASH
    return f"{average:.1f} ({len(bundle.evaluations)})"


def _truncate(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"
