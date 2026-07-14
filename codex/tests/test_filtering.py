from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from agent_run_ledger.domain import (
    Evaluation,
    Run,
    RunFilter,
    RunStatus,
)
from agent_run_ledger.sqlite_repository import SQLiteRunRepository

UTC = timezone.utc
BASE = datetime(2026, 7, 10, 8, 0, tzinfo=UTC)


@pytest.fixture
def repository(tmp_path: Path) -> SQLiteRunRepository:
    return SQLiteRunRepository(tmp_path / "ledger.db")


def create_run(
    repository: SQLiteRunRepository,
    *,
    project: str,
    model: str,
    task_type: str,
    hour: int,
    friction: int | None,
    status: RunStatus = RunStatus.INCOMPLETE,
) -> Run:
    started_at = BASE + timedelta(hours=hour)
    completed_at = (
        started_at + timedelta(minutes=10) if status is not RunStatus.INCOMPLETE else None
    )
    return repository.create_run(
        Run(
            id=None,
            project=project,
            model=model,
            task_type=task_type,
            task=f"Task {hour}",
            started_at=started_at,
            completed_at=completed_at,
            friction_score=friction,
            status=status,
        )
    )


def add_score(repository: SQLiteRunRepository, run: Run, score: int) -> None:
    assert run.id is not None
    repository.add_evaluation(
        Evaluation(
            id=None,
            run_id=run.id,
            evaluator="judge",
            criterion="quality",
            score=score,
            notes=None,
            created_at=run.started_at,
        )
    )


def ids(runs: list[Run]) -> list[int | None]:
    return [run.id for run in runs]


def test_exact_and_normalized_text_filters(repository: SQLiteRunRepository) -> None:
    matching = create_run(
        repository,
        project="Project 100%_safe",
        model="model's best",
        task_type="  Code   Review ",
        hour=1,
        friction=2,
    )
    create_run(
        repository,
        project="Project 100XXsafe",
        model="model's best-extra",
        task_type="research",
        hour=2,
        friction=2,
    )

    assert ids(repository.list_runs(RunFilter(project="Project 100%_safe"))) == [matching.id]
    assert ids(repository.list_runs(RunFilter(model="model's best"))) == [matching.id]
    assert ids(repository.list_runs(RunFilter(task_type="CODE review"))) == [matching.id]


def test_filters_combine_with_and(repository: SQLiteRunRepository) -> None:
    matching = create_run(
        repository,
        project="alpha",
        model="gpt-5",
        task_type="coding",
        hour=1,
        friction=2,
        status=RunStatus.SUCCEEDED,
    )
    add_score(repository, matching, 90)
    wrong_project = create_run(
        repository,
        project="beta",
        model="gpt-5",
        task_type="coding",
        hour=2,
        friction=1,
        status=RunStatus.SUCCEEDED,
    )
    add_score(repository, wrong_project, 95)
    low_score = create_run(
        repository,
        project="alpha",
        model="gpt-5",
        task_type="coding",
        hour=3,
        friction=1,
        status=RunStatus.SUCCEEDED,
    )
    add_score(repository, low_score, 70)

    result = repository.list_runs(
        RunFilter(
            project="alpha",
            model="gpt-5",
            task_type="coding",
            status=RunStatus.SUCCEEDED,
            min_evaluation=85,
            max_friction=2,
        )
    )

    assert ids(result) == [matching.id]


def test_time_range_is_inclusive(repository: SQLiteRunRepository) -> None:
    before = create_run(repository, project="p", model="m", task_type="t", hour=0, friction=None)
    lower = create_run(repository, project="p", model="m", task_type="t", hour=1, friction=None)
    upper = create_run(repository, project="p", model="m", task_type="t", hour=2, friction=None)
    after = create_run(repository, project="p", model="m", task_type="t", hour=3, friction=None)

    result = repository.list_runs(
        RunFilter(started_from=lower.started_at, started_to=upper.started_at)
    )

    assert ids(result) == [upper.id, lower.id]
    assert before.id not in ids(result)
    assert after.id not in ids(result)


def test_metric_filters_exclude_unknown_values(repository: SQLiteRunRepository) -> None:
    unknown = create_run(repository, project="p", model="m", task_type="t", hour=1, friction=None)
    evaluated = create_run(repository, project="p", model="m", task_type="t", hour=2, friction=3)
    add_score(repository, evaluated, 80)

    assert unknown.id not in ids(repository.list_runs(RunFilter(max_friction=5)))
    assert unknown.id not in ids(repository.list_runs(RunFilter(min_evaluation=0)))
    assert ids(repository.list_runs(RunFilter(max_friction=3, min_evaluation=80))) == [evaluated.id]


def test_minimum_evaluation_uses_per_run_average(repository: SQLiteRunRepository) -> None:
    run = create_run(repository, project="p", model="m", task_type="t", hour=1, friction=1)
    add_score(repository, run, 60)
    add_score(repository, run, 100)

    assert ids(repository.list_runs(RunFilter(min_evaluation=80))) == [run.id]
    assert repository.list_runs(RunFilter(min_evaluation=81)) == []


def test_child_fan_out_does_not_duplicate_runs(repository: SQLiteRunRepository) -> None:
    run = create_run(repository, project="p", model="m", task_type="t", hour=1, friction=1)
    add_score(repository, run, 80)
    add_score(repository, run, 90)

    result = repository.list_runs(RunFilter(min_evaluation=80))

    assert ids(result) == [run.id]
    assert [evaluation.score for evaluation in result[0].evaluations] == [80, 90]


def test_order_is_start_time_then_id_descending(repository: SQLiteRunRepository) -> None:
    older = create_run(repository, project="p", model="m", task_type="t", hour=1, friction=None)
    newer_first = create_run(
        repository, project="p", model="m", task_type="t", hour=2, friction=None
    )
    newer_second = repository.create_run(replace(newer_first, id=None, task="same timestamp"))

    assert ids(repository.list_runs(RunFilter())) == [newer_second.id, newer_first.id, older.id]
