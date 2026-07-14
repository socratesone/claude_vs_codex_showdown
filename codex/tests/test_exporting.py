from __future__ import annotations

import csv
import json
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from io import StringIO
from pathlib import Path

import pytest

from agent_run_ledger.domain import (
    Artifact,
    EntryKind,
    Evaluation,
    Run,
    RunEntry,
    RunStatus,
)
from agent_run_ledger.exporting import (
    ARTIFACT_HEADERS,
    ENTRY_HEADERS,
    EVALUATION_HEADERS,
    RUN_HEADERS,
    write_csv_directory,
    write_json,
    write_json_file,
)

UTC = timezone.utc


def _complete_run() -> Run:
    started_at = datetime(2026, 7, 13, 10, 0, tzinfo=timezone(timedelta(hours=2)))
    return Run(
        id=2,
        project="résumé, lab",
        model="model-b",
        task_type="code review",
        task="Review row one\nand row two",
        started_at=started_at,
        completed_at=started_at + timedelta(seconds=12, microseconds=500_000),
        input_tokens=100,
        output_tokens=25,
        cost_micros=1_234_567,
        status=RunStatus.SUCCEEDED,
        friction_score=2,
        evaluations=(
            Evaluation(
                id=2,
                run_id=2,
                evaluator="critic",
                criterion="style",
                score=80,
                notes=None,
                created_at=started_at + timedelta(seconds=2),
            ),
            Evaluation(
                id=1,
                run_id=2,
                evaluator="human",
                criterion="correctness, safety",
                score=90,
                notes="clear, concise\nnaïve case handled",
                created_at=started_at + timedelta(seconds=1),
            ),
        ),
        entries=(
            RunEntry(
                id=2,
                run_id=2,
                kind=EntryKind.ERROR,
                text="recovered\nafter retry",
                created_at=started_at + timedelta(seconds=4),
            ),
            RunEntry(
                id=1,
                run_id=2,
                kind=EntryKind.NOTE,
                text="useful, note",
                created_at=started_at + timedelta(seconds=3),
            ),
        ),
        artifacts=(
            Artifact(
                id=2,
                run_id=2,
                path="/tmp/report,final.json",
                created_at=started_at + timedelta(seconds=6),
            ),
            Artifact(
                id=1,
                run_id=2,
                path="/tmp/évidence.txt",
                created_at=started_at + timedelta(seconds=5),
            ),
        ),
    )


def _zero_run() -> Run:
    return Run(
        id=1,
        project="zero",
        model="model-a",
        task_type="research",
        task="Measure zero values",
        started_at=datetime(2026, 7, 13, tzinfo=UTC),
        completed_at=None,
        input_tokens=0,
        output_tokens=0,
        cost_micros=0,
        status=RunStatus.INCOMPLETE,
        friction_score=1,
    )


def test_json_is_nested_full_fidelity_and_stably_ordered() -> None:
    stream = StringIO()
    write_json(
        stream,
        [_complete_run(), _zero_run()],
        datetime(2026, 7, 13, 12, 30, 45, 123, tzinfo=UTC),
    )

    payload = json.loads(stream.getvalue())
    assert list(payload) == ["schema_version", "exported_at", "runs"]
    assert payload["schema_version"] == 1
    assert payload["exported_at"] == "2026-07-13T12:30:45.000123Z"
    assert [run["id"] for run in payload["runs"]] == [1, 2]

    zero, complete = payload["runs"]
    assert zero["estimated_cost_usd"] == "0.000000"
    assert zero["input_tokens"] == 0
    assert zero["evaluation_score"] is None
    assert zero["duration_seconds"] is None
    assert complete["estimated_cost_usd"] == "1.234567"
    assert complete["started_at"] == "2026-07-13T08:00:00.000000Z"
    assert complete["duration_seconds"] == 12.5
    assert complete["evaluation_score"] == 85.0
    assert [item["id"] for item in complete["evaluations"]] == [1, 2]
    assert [item["id"] for item in complete["entries"]] == [1, 2]
    assert [item["id"] for item in complete["artifacts"]] == [1, 2]
    assert complete["evaluations"][0]["notes"] == "clear, concise\nnaïve case handled"
    assert stream.getvalue().endswith("\n")


def test_csv_is_normalized_lossless_and_stably_ordered(tmp_path: Path) -> None:
    destination = tmp_path / "export"
    write_csv_directory(destination, [_complete_run(), _zero_run()])

    assert {path.name for path in destination.iterdir()} == {
        "runs.csv",
        "evaluations.csv",
        "entries.csv",
        "artifacts.csv",
    }
    runs = _read_csv(destination / "runs.csv")
    evaluations = _read_csv(destination / "evaluations.csv")
    entries = _read_csv(destination / "entries.csv")
    artifacts = _read_csv(destination / "artifacts.csv")

    assert tuple(runs[0]) == RUN_HEADERS
    assert [row["id"] for row in runs] == ["1", "2"]
    assert runs[0]["estimated_cost_usd"] == "0.000000"
    assert runs[0]["evaluation_score"] == ""
    assert runs[1]["task"] == "Review row one\nand row two"
    assert tuple(evaluations[0]) == EVALUATION_HEADERS
    assert [row["id"] for row in evaluations] == ["1", "2"]
    assert evaluations[0]["notes"] == "clear, concise\nnaïve case handled"
    assert tuple(entries[0]) == ENTRY_HEADERS
    assert entries[1]["text"] == "recovered\nafter retry"
    assert tuple(artifacts[0]) == ARTIFACT_HEADERS
    assert artifacts[0]["path"] == "/tmp/évidence.txt"


def test_empty_csv_export_still_writes_all_headers(tmp_path: Path) -> None:
    destination = tmp_path / "empty"
    write_csv_directory(destination, [])

    expected_headers = {
        "runs.csv": RUN_HEADERS,
        "evaluations.csv": EVALUATION_HEADERS,
        "entries.csv": ENTRY_HEADERS,
        "artifacts.csv": ARTIFACT_HEADERS,
    }
    for filename, headers in expected_headers.items():
        with (destination / filename).open(encoding="utf-8", newline="") as stream:
            assert next(csv.reader(stream)) == list(headers)
            assert list(stream) == []


def test_csv_refuses_nonempty_directory_without_changing_it(tmp_path: Path) -> None:
    destination = tmp_path / "occupied"
    destination.mkdir()
    marker = destination / "keep.txt"
    marker.write_text("mine", encoding="utf-8")

    with pytest.raises(FileExistsError, match="not an empty directory"):
        write_csv_directory(destination, [])

    assert marker.read_text(encoding="utf-8") == "mine"
    assert list(destination.iterdir()) == [marker]


def test_json_file_refuses_to_replace_existing_file(tmp_path: Path) -> None:
    destination = tmp_path / "runs.json"
    destination.write_text("keep", encoding="utf-8")

    with pytest.raises(FileExistsError):
        write_json_file(destination, [_zero_run()], datetime.now(UTC))

    assert destination.read_text(encoding="utf-8") == "keep"


def test_writers_accept_new_json_file_and_existing_empty_csv_directory(tmp_path: Path) -> None:
    json_path = tmp_path / "runs.json"
    write_json_file(json_path, [_zero_run()], datetime(2026, 7, 13, tzinfo=UTC))
    assert json.loads(json_path.read_text(encoding="utf-8"))["runs"][0]["id"] == 1

    csv_directory = tmp_path / "csv"
    csv_directory.mkdir()
    write_csv_directory(csv_directory, [replace(_zero_run(), cost_micros=None)])
    assert _read_csv(csv_directory / "runs.csv")[0]["estimated_cost_usd"] == ""


def test_export_requires_persisted_record_ids() -> None:
    unsaved = replace(_zero_run(), id=None)

    with pytest.raises(ValueError, match="persisted records"):
        write_json(StringIO(), [unsaved], datetime.now(UTC))


def test_export_rejects_naive_export_timestamp() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        write_json(StringIO(), [], datetime(2026, 7, 13))


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))
