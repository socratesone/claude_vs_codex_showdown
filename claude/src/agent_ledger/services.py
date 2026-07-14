"""Use-cases: load a domain object, apply a rule, save.

No parsing, no formatting, no SQL — those belong to the cli, reporting,
and storage layers respectively.
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal

from agent_ledger.domain.errors import NotFoundError, ValidationError
from agent_ledger.domain.filters import RunFilter
from agent_ledger.domain.models import (
    Artifact,
    Evaluation,
    Note,
    NoteKind,
    Run,
    RunBundle,
    Status,
)
from agent_ledger.storage.repository import SqliteRepository

UPDATABLE_FIELDS = (
    "project",
    "agent",
    "task",
    "task_type",
    "started_at",
    "input_tokens",
    "output_tokens",
    "cost",
    "friction",
)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def create_run(
    repo: SqliteRepository,
    *,
    project: str,
    agent: str,
    task: str,
    task_type: str | None = None,
    started_at: datetime | None = None,
    input_tokens: int | None = None,
    output_tokens: int | None = None,
    cost: Decimal | None = None,
    friction: int | None = None,
) -> Run:
    run = Run(
        project=project,
        agent=agent,
        task=task,
        task_type=task_type,
        started_at=started_at if started_at is not None else utc_now(),
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cost=cost,
        friction=friction,
    )
    return repo.insert_run(run)


def finish_run(
    repo: SqliteRepository,
    run_id: int,
    status: Status,
    *,
    completed_at: datetime | None = None,
    force: bool = False,
    input_tokens: int | None = None,
    output_tokens: int | None = None,
    cost: Decimal | None = None,
    friction: int | None = None,
    error: str | None = None,
) -> Run:
    run = _existing_run(repo, run_id)
    run.finish(status, completed_at if completed_at is not None else utc_now(), force=force)
    _apply_updates(
        run,
        _provided(
            input_tokens=input_tokens, output_tokens=output_tokens, cost=cost, friction=friction
        ),
    )
    repo.update_run(run)
    if error is not None:
        add_note(repo, run_id, error, kind=NoteKind.ERROR)
    return run


def update_run(repo: SqliteRepository, run_id: int, **updates: object) -> Run:
    """Update any of UPDATABLE_FIELDS; a field left out stays as it was."""
    unknown = set(updates) - set(UPDATABLE_FIELDS)
    if unknown:
        raise ValidationError(f"cannot update: {', '.join(sorted(unknown))}")
    if not updates:
        raise ValidationError("nothing to update")
    run = _existing_run(repo, run_id)
    _apply_updates(run, updates)
    repo.update_run(run)
    return run


def add_evaluation(
    repo: SqliteRepository,
    run_id: int,
    *,
    evaluator: str,
    score: int,
    criteria: str | None = None,
    notes: str | None = None,
    created_at: datetime | None = None,
) -> Evaluation:
    _existing_run(repo, run_id)
    evaluation = Evaluation(
        run_id=run_id,
        evaluator=evaluator,
        score=score,
        created_at=created_at if created_at is not None else utc_now(),
        criteria=criteria,
        notes=notes,
    )
    return repo.insert_evaluation(evaluation)


def add_note(
    repo: SqliteRepository,
    run_id: int,
    text: str,
    *,
    kind: NoteKind = NoteKind.NOTE,
    created_at: datetime | None = None,
) -> Note:
    _existing_run(repo, run_id)
    note = Note(
        run_id=run_id,
        kind=kind,
        text=text,
        created_at=created_at if created_at is not None else utc_now(),
    )
    return repo.insert_note(note)


def add_artifact(
    repo: SqliteRepository,
    run_id: int,
    path: str,
    *,
    created_at: datetime | None = None,
) -> Artifact:
    _existing_run(repo, run_id)
    artifact = Artifact(
        run_id=run_id,
        path=path,
        created_at=created_at if created_at is not None else utc_now(),
    )
    return repo.insert_artifact(artifact)


def get_bundle(repo: SqliteRepository, run_id: int) -> RunBundle:
    return _bundle(repo, _existing_run(repo, run_id))


def list_bundles(repo: SqliteRepository, run_filter: RunFilter) -> list[RunBundle]:
    return [_bundle(repo, run) for run in repo.list_runs(run_filter)]


def _existing_run(repo: SqliteRepository, run_id: int) -> Run:
    run = repo.get_run(run_id)
    if run is None:
        raise NotFoundError(f"run {run_id} not found")
    return run


def _bundle(repo: SqliteRepository, run: Run) -> RunBundle:
    return RunBundle(
        run=run,
        evaluations=repo.evaluations_for(run.id),
        notes=repo.notes_for(run.id),
        artifacts=repo.artifacts_for(run.id),
    )


def _apply_updates(run: Run, updates: dict) -> None:
    for name, value in updates.items():
        setattr(run, name, value)
    run.validate()


def _provided(**candidates) -> dict:
    return {name: value for name, value in candidates.items() if value is not None}
