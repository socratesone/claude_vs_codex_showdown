"""JSON and CSV export formatting for ledger runs."""

from __future__ import annotations

import csv
import json
from collections.abc import Iterable, Mapping, Sequence
from datetime import datetime, timezone
from decimal import Decimal
from enum import Enum
from pathlib import Path
from typing import TextIO

from agent_run_ledger.domain import Run

SCHEMA_VERSION = 1

RUN_HEADERS = (
    "id",
    "project",
    "model",
    "task_type",
    "task",
    "started_at",
    "completed_at",
    "input_tokens",
    "output_tokens",
    "estimated_cost_usd",
    "status",
    "friction_score",
    "evaluation_score",
    "duration_seconds",
)
EVALUATION_HEADERS = (
    "id",
    "run_id",
    "evaluator",
    "criterion",
    "score",
    "notes",
    "created_at",
)
ENTRY_HEADERS = ("id", "run_id", "kind", "text", "created_at")
ARTIFACT_HEADERS = ("id", "run_id", "path", "created_at")


def write_json(stream: TextIO, runs: Sequence[Run], exported_at: datetime) -> None:
    """Write a deterministic, nested JSON document to ``stream``."""
    document = {
        "schema_version": SCHEMA_VERSION,
        "exported_at": _timestamp(exported_at),
        "runs": [_run_document(run) for run in sorted(runs, key=lambda item: _id(item.id))],
    }
    json.dump(document, stream, ensure_ascii=False, indent=2)
    stream.write("\n")


def write_json_file(path: Path, runs: Sequence[Run], exported_at: datetime) -> None:
    """Write JSON to a new file, refusing to replace an existing path."""
    with path.open("x", encoding="utf-8", newline="") as stream:
        write_json(stream, runs, exported_at)


def write_csv_directory(directory: Path, runs: Sequence[Run]) -> None:
    """Write four normalized CSV files to a new or empty directory."""
    _prepare_directory(directory)
    ordered_runs = sorted(runs, key=lambda item: _id(item.id))
    evaluations = sorted(
        (evaluation for run in ordered_runs for evaluation in run.evaluations),
        key=lambda item: _id(item.id),
    )
    entries = sorted(
        (entry for run in ordered_runs for entry in run.entries),
        key=lambda item: _id(item.id),
    )
    artifacts = sorted(
        (artifact for run in ordered_runs for artifact in run.artifacts),
        key=lambda item: _id(item.id),
    )

    _write_csv(directory / "runs.csv", RUN_HEADERS, _run_rows(ordered_runs))
    _write_csv(
        directory / "evaluations.csv",
        EVALUATION_HEADERS,
        (
            {
                "id": evaluation.id,
                "run_id": evaluation.run_id,
                "evaluator": evaluation.evaluator,
                "criterion": evaluation.criterion,
                "score": evaluation.score,
                "notes": _empty_if_none(evaluation.notes),
                "created_at": _timestamp(evaluation.created_at),
            }
            for evaluation in evaluations
        ),
    )
    _write_csv(
        directory / "entries.csv",
        ENTRY_HEADERS,
        (
            {
                "id": entry.id,
                "run_id": entry.run_id,
                "kind": _value(entry.kind),
                "text": entry.text,
                "created_at": _timestamp(entry.created_at),
            }
            for entry in entries
        ),
    )
    _write_csv(
        directory / "artifacts.csv",
        ARTIFACT_HEADERS,
        (
            {
                "id": artifact.id,
                "run_id": artifact.run_id,
                "path": str(artifact.path),
                "created_at": _timestamp(artifact.created_at),
            }
            for artifact in artifacts
        ),
    )


def _run_document(run: Run) -> dict[str, object]:
    return {
        "id": run.id,
        "project": run.project,
        "model": run.model,
        "task_type": run.task_type,
        "task": run.task,
        "started_at": _timestamp(run.started_at),
        "completed_at": _optional_timestamp(run.completed_at),
        "input_tokens": run.input_tokens,
        "output_tokens": run.output_tokens,
        "estimated_cost_usd": _cost(run.cost_micros),
        "status": _value(run.status),
        "friction_score": run.friction_score,
        "evaluation_score": run.evaluation_score,
        "duration_seconds": run.duration_seconds,
        "evaluations": [
            {
                "id": evaluation.id,
                "run_id": evaluation.run_id,
                "evaluator": evaluation.evaluator,
                "criterion": evaluation.criterion,
                "score": evaluation.score,
                "notes": evaluation.notes,
                "created_at": _timestamp(evaluation.created_at),
            }
            for evaluation in sorted(run.evaluations, key=lambda item: _id(item.id))
        ],
        "entries": [
            {
                "id": entry.id,
                "run_id": entry.run_id,
                "kind": _value(entry.kind),
                "text": entry.text,
                "created_at": _timestamp(entry.created_at),
            }
            for entry in sorted(run.entries, key=lambda item: _id(item.id))
        ],
        "artifacts": [
            {
                "id": artifact.id,
                "run_id": artifact.run_id,
                "path": str(artifact.path),
                "created_at": _timestamp(artifact.created_at),
            }
            for artifact in sorted(run.artifacts, key=lambda item: _id(item.id))
        ],
    }


def _run_rows(runs: Sequence[Run]) -> list[dict[str, object]]:
    return [
        {
            "id": run.id,
            "project": run.project,
            "model": run.model,
            "task_type": run.task_type,
            "task": run.task,
            "started_at": _timestamp(run.started_at),
            "completed_at": _optional_timestamp(run.completed_at),
            "input_tokens": _empty_if_none(run.input_tokens),
            "output_tokens": _empty_if_none(run.output_tokens),
            "estimated_cost_usd": _empty_if_none(_cost(run.cost_micros)),
            "status": _value(run.status),
            "friction_score": _empty_if_none(run.friction_score),
            "evaluation_score": _empty_if_none(run.evaluation_score),
            "duration_seconds": _empty_if_none(run.duration_seconds),
        }
        for run in runs
    ]


def _prepare_directory(directory: Path) -> None:
    if directory.exists():
        if not directory.is_dir() or any(directory.iterdir()):
            raise FileExistsError(f"CSV destination is not an empty directory: {directory}")
        return
    directory.mkdir(parents=True)


def _write_csv(path: Path, headers: tuple[str, ...], rows: Iterable[Mapping[str, object]]) -> None:
    with path.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=headers, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def _timestamp(value: datetime) -> str:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("export timestamps must be timezone-aware")
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def _optional_timestamp(value: datetime | None) -> str | None:
    return None if value is None else _timestamp(value)


def _cost(cost_micros: int | None) -> str | None:
    if cost_micros is None:
        return None
    return f"{Decimal(cost_micros) / Decimal(1_000_000):.6f}"


def _value(value: Enum | str) -> str:
    return str(value.value) if isinstance(value, Enum) else value


def _empty_if_none(value: object | None) -> object:
    return "" if value is None else value


def _id(value: int | None) -> int:
    if value is None:
        raise ValueError("exports require persisted records with integer IDs")
    return value
