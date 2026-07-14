"""Application use cases coordinating the pure domain and repository boundary."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from agent_run_ledger.analysis import (
    GroupBy,
    GroupStatistics,
    RunComparison,
    aggregate_statistics,
    compare_runs,
)
from agent_run_ledger.domain import (
    Artifact,
    EntryKind,
    Evaluation,
    Run,
    RunEntry,
    RunFilter,
    RunPatch,
    RunStatus,
    utc_now,
)
from agent_run_ledger.repository import RunRepository

Clock = Callable[[], datetime]


def create_run(
    repository: RunRepository,
    *,
    project: str,
    model: str,
    task_type: str,
    task: str,
    started_at: datetime | None = None,
    input_tokens: int | None = None,
    output_tokens: int | None = None,
    cost_micros: int | None = None,
    friction_score: int | None = None,
    clock: Clock = utc_now,
) -> Run:
    run = Run(
        id=None,
        project=project,
        model=model,
        task_type=task_type,
        task=task,
        started_at=started_at if started_at is not None else clock(),
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cost_micros=cost_micros,
        friction_score=friction_score,
    )
    return repository.create_run(run)


def update_run(repository: RunRepository, run_id: int, patch: RunPatch) -> Run:
    current = repository.get_run(run_id)
    return repository.update_run(current.apply_patch(patch))


def transition_run(
    repository: RunRepository,
    run_id: int,
    status: RunStatus,
    *,
    completed_at: datetime | None = None,
    clock: Clock = utc_now,
) -> Run:
    current = repository.get_run(run_id)
    if current.status is status:
        return current
    transitioned = current.transition(status, completed_at if completed_at is not None else clock())
    return repository.update_run(transitioned)


def add_evaluation(
    repository: RunRepository,
    run_id: int,
    *,
    evaluator: str,
    criterion: str,
    score: int,
    notes: str | None = None,
    clock: Clock = utc_now,
) -> Evaluation:
    repository.get_run(run_id)
    return repository.add_evaluation(
        Evaluation(
            id=None,
            run_id=run_id,
            evaluator=evaluator,
            criterion=criterion,
            score=score,
            notes=notes,
            created_at=clock(),
        )
    )


def add_entry(
    repository: RunRepository,
    run_id: int,
    *,
    kind: EntryKind,
    text: str,
    clock: Clock = utc_now,
) -> RunEntry:
    repository.get_run(run_id)
    return repository.add_entry(
        RunEntry(
            id=None,
            run_id=run_id,
            kind=kind,
            text=text,
            created_at=clock(),
        )
    )


def add_artifact(
    repository: RunRepository,
    run_id: int,
    path: str | Path,
    *,
    clock: Clock = utc_now,
) -> Artifact:
    repository.get_run(run_id)
    absolute_path = str(Path(path).expanduser().resolve(strict=False))
    return repository.add_artifact(
        Artifact(id=None, run_id=run_id, path=absolute_path, created_at=clock())
    )


def list_runs(repository: RunRepository, run_filter: RunFilter) -> list[Run]:
    return repository.list_runs(run_filter)


def compare(repository: RunRepository, run_a_id: int, run_b_id: int) -> RunComparison:
    return compare_runs(repository.get_run(run_a_id), repository.get_run(run_b_id))


def statistics(
    repository: RunRepository, run_filter: RunFilter, group_by: GroupBy
) -> list[GroupStatistics]:
    return aggregate_statistics(repository.list_runs(run_filter), group_by)
