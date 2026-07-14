"""Flat CSV export: one row per run for spreadsheets and dataframes.

Children collapse to derived scalar columns (counts and the eval average);
full fidelity is the JSON exporter's job.
"""
from __future__ import annotations

import csv
import io

from agent_ledger.domain.models import Note, NoteKind, RunBundle
from agent_ledger.domain.stats import eval_average
from agent_ledger.exporting.serialize import cost_text, duration_seconds, iso

CSV_COLUMNS = [
    "id",
    "project",
    "agent",
    "task",
    "task_type",
    "status",
    "started_at",
    "completed_at",
    "duration_seconds",
    "input_tokens",
    "output_tokens",
    "cost",
    "friction",
    "eval_score_avg",
    "eval_count",
    "note_count",
    "error_count",
    "artifact_count",
]


def export_csv(bundles: list[RunBundle]) -> str:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(CSV_COLUMNS)
    for bundle in bundles:
        writer.writerow(_row(bundle))
    return buffer.getvalue()


def _row(bundle: RunBundle) -> list:
    run = bundle.run
    return [
        run.id,
        run.project,
        run.agent,
        run.task,
        run.task_type,
        run.status.value,
        iso(run.started_at),
        iso(run.completed_at),
        duration_seconds(run),
        run.input_tokens,
        run.output_tokens,
        cost_text(run.cost),
        run.friction,
        eval_average(bundle.evaluations),
        len(bundle.evaluations),
        _count(bundle.notes, NoteKind.NOTE),
        _count(bundle.notes, NoteKind.ERROR),
        len(bundle.artifacts),
    ]


def _count(notes: list[Note], kind: NoteKind) -> int:
    return sum(1 for note in notes if note.kind is kind)
