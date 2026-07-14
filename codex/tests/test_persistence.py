from __future__ import annotations

import sqlite3
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from agent_run_ledger.domain import (
    Artifact,
    EntryKind,
    Evaluation,
    Run,
    RunEntry,
    RunFilter,
    RunStatus,
)
from agent_run_ledger.repository import RepositoryError
from agent_run_ledger.sqlite_repository import SQLiteRunRepository

UTC = timezone.utc
START = datetime(2026, 7, 13, 12, 0, tzinfo=UTC)


def new_run(*, started_at: datetime = START) -> Run:
    return Run(
        id=None,
        project="ledger",
        model="gpt-5",
        task_type="code review",
        task="Review the persistence boundary",
        started_at=started_at,
        input_tokens=None,
        output_tokens=0,
        cost_micros=None,
        friction_score=None,
    )


@pytest.fixture
def database(tmp_path: Path) -> Path:
    return tmp_path / "data" / "ledger.sqlite3"


@pytest.fixture
def repository(database: Path) -> SQLiteRunRepository:
    return SQLiteRunRepository(database)


def test_bootstraps_version_one_schema_and_is_idempotent(database: Path) -> None:
    SQLiteRunRepository(database)
    SQLiteRunRepository(database)

    with sqlite3.connect(database) as connection:
        version = connection.execute("PRAGMA user_version").fetchone()[0]
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
            )
        }

    assert version == 1
    assert tables == {"runs", "evaluations", "entries", "artifacts"}


def test_rejects_a_newer_schema_version(database: Path) -> None:
    database.parent.mkdir(parents=True)
    with sqlite3.connect(database) as connection:
        connection.execute("PRAGMA user_version = 2")

    with pytest.raises(RepositoryError, match="newer than supported"):
        SQLiteRunRepository(database)


def test_run_and_children_survive_reopening(database: Path, tmp_path: Path) -> None:
    repository = SQLiteRunRepository(database)
    created = repository.create_run(new_run())
    assert created.id is not None
    earlier = START + timedelta(minutes=1)
    later = START + timedelta(minutes=2)

    first_evaluation = repository.add_evaluation(
        Evaluation(
            id=None,
            run_id=created.id,
            evaluator="human",
            criterion="correctness",
            score=91,
            notes=None,
            created_at=later,
        )
    )
    second_evaluation = repository.add_evaluation(
        Evaluation(
            id=None,
            run_id=created.id,
            evaluator="judge",
            criterion="clarity",
            score=83,
            notes="Clear, with one small omission",
            created_at=earlier,
        )
    )
    error = repository.add_entry(
        RunEntry(
            id=None,
            run_id=created.id,
            kind=EntryKind.ERROR,
            text="Transient failure",
            created_at=later,
        )
    )
    note = repository.add_entry(
        RunEntry(
            id=None,
            run_id=created.id,
            kind=EntryKind.NOTE,
            text="Retried successfully",
            created_at=earlier,
        )
    )
    artifact = repository.add_artifact(
        Artifact(
            id=None,
            run_id=created.id,
            path=str(tmp_path / "missing" / "report.json"),
            created_at=earlier,
        )
    )

    loaded = SQLiteRunRepository(database).get_run(created.id)

    assert loaded.id == created.id
    assert loaded.input_tokens is None
    assert loaded.output_tokens == 0
    assert loaded.evaluations == (second_evaluation, first_evaluation)
    assert loaded.entries == (note, error)
    assert loaded.artifacts == (artifact,)


def test_update_replaces_only_run_data_and_preserves_children(
    repository: SQLiteRunRepository,
) -> None:
    created = repository.create_run(new_run())
    assert created.id is not None
    evaluation = repository.add_evaluation(
        Evaluation(
            id=None,
            run_id=created.id,
            evaluator="judge",
            criterion="quality",
            score=88,
            notes=None,
            created_at=START,
        )
    )
    completed_at = START + timedelta(seconds=45)

    updated = repository.update_run(
        replace(
            created,
            task="Updated task",
            input_tokens=0,
            cost_micros=123_456,
            friction_score=1,
            status=RunStatus.SUCCEEDED,
            completed_at=completed_at,
        )
    )

    assert updated.task == "Updated task"
    assert updated.input_tokens == 0
    assert updated.cost_micros == 123_456
    assert updated.status is RunStatus.SUCCEEDED
    assert updated.completed_at == completed_at
    assert updated.evaluations == (evaluation,)


def test_missing_and_invalid_identity_operations_fail(repository: SQLiteRunRepository) -> None:
    with pytest.raises(RepositoryError, match="run 404 was not found"):
        repository.get_run(404)
    with pytest.raises(RepositoryError, match="without an id"):
        repository.update_run(new_run())
    with pytest.raises(RepositoryError, match="already have an id"):
        repository.create_run(replace(new_run(), id=7))


def test_foreign_keys_are_enabled_for_each_repository_write(
    repository: SQLiteRunRepository,
) -> None:
    orphan = Evaluation(
        id=None,
        run_id=999,
        evaluator="judge",
        criterion="quality",
        score=80,
        notes=None,
        created_at=START,
    )

    with pytest.raises(RepositoryError, match="FOREIGN KEY constraint failed"):
        repository.add_evaluation(orphan)


def test_rejected_aggregate_create_does_not_insert_a_partial_run(
    repository: SQLiteRunRepository,
) -> None:
    evaluation = Evaluation(
        id=None,
        run_id=1,
        evaluator="judge",
        criterion="quality",
        score=80,
        notes=None,
        created_at=START,
    )

    with pytest.raises(RepositoryError, match="create child records"):
        repository.create_run(replace(new_run(), evaluations=(evaluation,)))

    assert repository.list_runs(RunFilter()) == []


def test_database_constraints_and_integrity_check(
    repository: SQLiteRunRepository, database: Path
) -> None:
    repository.create_run(new_run())

    with sqlite3.connect(database) as connection:
        with pytest.raises(sqlite3.IntegrityError, match="CHECK constraint failed"):
            connection.execute(
                """
                INSERT INTO runs (
                    project, model, task_type, task, started_at, status, friction_score
                ) VALUES ('p', 'm', 't', 'task', '2026-01-01T00:00:00.000000Z',
                          'incomplete', 9)
                """
            )
        integrity = connection.execute("PRAGMA integrity_check").fetchone()[0]

    assert integrity == "ok"
