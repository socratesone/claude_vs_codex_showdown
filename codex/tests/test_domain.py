from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from agent_run_ledger.domain import (
    UNSET,
    Artifact,
    EntryKind,
    Evaluation,
    Run,
    RunEntry,
    RunFilter,
    RunPatch,
    RunStatus,
    ValidationError,
    format_cost_micros,
    format_timestamp,
    micros_to_usd,
    normalize_task_type,
    normalize_timestamp,
    parse_timestamp,
    usd_to_micros,
)

START = datetime(2026, 7, 13, 12, tzinfo=timezone.utc)


def make_run(**changes: object) -> Run:
    values: dict[str, object] = {
        "id": 1,
        "project": "Ledger",
        "model": "gpt-5",
        "task_type": "Code Review",
        "task": "Review implementation",
        "started_at": START,
    }
    values.update(changes)
    return Run(**values)  # type: ignore[arg-type]


def make_evaluation(
    score: int = 80, *, run_id: int = 1, evaluation_id: int | None = 1
) -> Evaluation:
    return Evaluation(
        id=evaluation_id,
        run_id=run_id,
        evaluator="human",
        criterion="correctness",
        score=score,
        created_at=START,
    )


def test_timestamps_are_timezone_aware_utc_and_deterministic() -> None:
    mountain = datetime(2026, 7, 13, 6, 30, 1, 123, tzinfo=timezone(timedelta(hours=-6)))
    normalized = normalize_timestamp(mountain)
    assert normalized == datetime(2026, 7, 13, 12, 30, 1, 123, tzinfo=timezone.utc)
    assert format_timestamp(mountain) == "2026-07-13T12:30:01.000123Z"
    assert parse_timestamp("2026-07-13T12:30:01.000123Z") == normalized

    with pytest.raises(ValidationError, match="timezone"):
        normalize_timestamp(datetime(2026, 7, 13))
    with pytest.raises(ValidationError, match="invalid ISO"):
        parse_timestamp("not-a-date")
    with pytest.raises(ValidationError, match="timezone"):
        parse_timestamp("2026-07-13T12:00:00")


def test_task_type_is_normalized_and_required() -> None:
    assert normalize_task_type("  Code\t  REVIEW  ") == "code review"
    with pytest.raises(ValidationError, match="task type"):
        normalize_task_type("  \n ")


@pytest.mark.parametrize(
    ("amount", "micros"),
    [
        ("0", 0),
        ("1", 1_000_000),
        ("0.000001", 1),
        (Decimal("12.345600"), 12_345_600),
    ],
)
def test_cost_conversion_is_exact(amount: str | Decimal, micros: int) -> None:
    assert usd_to_micros(amount) == micros
    assert micros_to_usd(micros) == Decimal(micros) / Decimal(1_000_000)
    assert format_cost_micros(micros) == f"{Decimal(micros) / Decimal(1_000_000):.6f}"


@pytest.mark.parametrize("amount", ["-0.01", "0.0000001", "NaN", "Infinity", "bad"])
def test_cost_rejects_invalid_values(amount: str) -> None:
    with pytest.raises(ValidationError):
        usd_to_micros(amount)


def test_cost_rejects_negative_micros_and_boolean_values() -> None:
    with pytest.raises(ValidationError, match="nonnegative"):
        micros_to_usd(-1)
    with pytest.raises(ValidationError, match="nonnegative"):
        micros_to_usd(True)


def test_evaluation_normalizes_text_and_enforces_boundaries() -> None:
    evaluation = Evaluation(
        id=None,
        run_id=1,
        evaluator=" human ",
        criterion=" correctness ",
        score=0,
        notes="   ",
        created_at=START,
    )
    assert evaluation.evaluator == "human"
    assert evaluation.criterion == "correctness"
    assert evaluation.notes is None

    assert replace(evaluation, score=100).score == 100
    for score in (-1, 101, True):
        with pytest.raises(ValidationError, match="score"):
            replace(evaluation, score=score)
    with pytest.raises(ValidationError, match="evaluator"):
        replace(evaluation, evaluator=" ")
    with pytest.raises(ValidationError, match="criterion"):
        replace(evaluation, criterion=" ")
    with pytest.raises(ValidationError, match="run id"):
        replace(evaluation, run_id=0)


def test_entries_and_artifacts_validate_and_normalize() -> None:
    entry = RunEntry(
        id=None,
        run_id=1,
        kind=EntryKind.NOTE,
        text=" note ",
        created_at=START,
    )
    artifact = Artifact(
        id=None,
        run_id=1,
        path=" /tmp/report.json ",
        created_at=START,
    )
    assert entry.text == "note"
    assert artifact.path == "/tmp/report.json"

    with pytest.raises(ValidationError, match="entry text"):
        replace(entry, text=" ")
    with pytest.raises(ValidationError, match="artifact path"):
        replace(artifact, path=" ")
    with pytest.raises(ValidationError, match="positive"):
        replace(artifact, id=0)


@pytest.mark.parametrize("field", ["project", "model", "task", "task_type"])
def test_run_requires_nonempty_identity_fields(field: str) -> None:
    with pytest.raises(ValidationError):
        make_run(**{field: " "})


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("input_tokens", -1),
        ("output_tokens", -1),
        ("cost_micros", -1),
        ("friction_score", 0),
        ("friction_score", 6),
        ("friction_score", True),
    ],
)
def test_run_rejects_invalid_telemetry(field: str, value: object) -> None:
    with pytest.raises(ValidationError):
        make_run(**{field: value})


def test_run_status_and_completion_timestamp_are_consistent() -> None:
    completed = make_run(status=RunStatus.SUCCEEDED, completed_at=START + timedelta(seconds=5))
    assert completed.duration_seconds == 5

    with pytest.raises(ValidationError, match="require"):
        make_run(status=RunStatus.FAILED)
    with pytest.raises(ValidationError, match="incomplete"):
        make_run(completed_at=START)
    with pytest.raises(ValidationError, match="precede"):
        make_run(status=RunStatus.CANCELLED, completed_at=START - timedelta(microseconds=1))


def test_run_derives_tokens_and_mean_evaluation_without_overwriting_records() -> None:
    run = make_run(
        input_tokens=3,
        output_tokens=7,
        evaluations=(make_evaluation(80), make_evaluation(100, evaluation_id=2)),
    )
    assert run.total_tokens == 10
    assert run.evaluation_score == 90
    assert len(run.evaluations) == 2
    assert replace(run, output_tokens=None).total_tokens is None
    assert replace(run, evaluations=()).evaluation_score is None


def test_child_records_must_belong_to_the_loaded_run() -> None:
    with pytest.raises(ValidationError, match="belong"):
        make_run(evaluations=(make_evaluation(run_id=2),))
    foreign_entry = RunEntry(id=1, run_id=2, kind=EntryKind.ERROR, text="error", created_at=START)
    with pytest.raises(ValidationError, match="belong"):
        make_run(entries=(foreign_entry,))
    foreign_artifact = Artifact(id=1, run_id=2, path="/tmp/a", created_at=START)
    with pytest.raises(ValidationError, match="belong"):
        make_run(artifacts=(foreign_artifact,))


def test_terminal_transition_is_idempotent_and_outcome_is_immutable() -> None:
    run = make_run(status=RunStatus.INCOMPLETE)
    completed_at = START + timedelta(minutes=1)
    completed = run.transition(RunStatus.SUCCEEDED, completed_at)
    assert completed.status is RunStatus.SUCCEEDED
    assert completed.completed_at == completed_at
    assert completed.transition(RunStatus.SUCCEEDED, completed_at + timedelta(days=1)) is completed

    with pytest.raises(ValidationError, match="outcome"):
        completed.transition(RunStatus.FAILED, completed_at)
    with pytest.raises(ValidationError, match="reopened"):
        run.transition(RunStatus.INCOMPLETE, completed_at)
    with pytest.raises(ValidationError, match="precede"):
        run.transition(RunStatus.CANCELLED, START - timedelta(seconds=1))


def test_patch_changes_only_supplied_fields_and_can_clear_telemetry() -> None:
    original = make_run(
        input_tokens=1,
        output_tokens=2,
        cost_micros=3,
        friction_score=4,
    )
    unchanged = original.apply_patch(RunPatch())
    assert unchanged == original
    assert RunPatch().project is UNSET

    patched = original.apply_patch(
        RunPatch(
            project=" New Project ",
            model="new-model",
            task_type="  RESEARCH  ",
            task="New task",
            started_at=START + timedelta(seconds=1),
            input_tokens=None,
            output_tokens=20,
            cost_micros=None,
            friction_score=None,
        )
    )
    assert patched.project == "New Project"
    assert patched.model == "new-model"
    assert patched.task_type == "research"
    assert patched.task == "New task"
    assert patched.started_at == START + timedelta(seconds=1)
    assert patched.input_tokens is None
    assert patched.output_tokens == 20
    assert patched.cost_micros is None
    assert patched.friction_score is None


def test_completion_timestamp_can_only_be_patched_on_terminal_run() -> None:
    with pytest.raises(ValidationError, match="incomplete"):
        make_run().apply_patch(RunPatch(completed_at=START + timedelta(seconds=1)))

    completed = make_run(
        status=RunStatus.SUCCEEDED,
        completed_at=START + timedelta(seconds=10),
    )
    corrected = completed.apply_patch(RunPatch(completed_at=START + timedelta(seconds=20)))
    assert corrected.duration_seconds == 20


def test_filter_normalizes_values_and_combines_all_constraints() -> None:
    run = make_run(
        project="Exact",
        model="Model",
        task_type="Code Review",
        started_at=START,
        friction_score=2,
        evaluations=(make_evaluation(90),),
    )
    matching = RunFilter(
        project=" Exact ",
        model=" Model ",
        task_type="  CODE  review ",
        status=RunStatus.INCOMPLETE,
        started_from=START,
        started_to=START,
        min_evaluation=90,
        max_friction=2,
    )
    assert matching.matches(run)
    assert matching.task_type == "code review"

    nonmatching = (
        RunFilter(project="Other"),
        RunFilter(model="other"),
        RunFilter(task_type="research"),
        RunFilter(status=RunStatus.FAILED),
        RunFilter(started_from=START + timedelta(seconds=1)),
        RunFilter(started_to=START - timedelta(seconds=1)),
        RunFilter(min_evaluation=91),
        RunFilter(max_friction=1),
    )
    assert all(not run_filter.matches(run) for run_filter in nonmatching)
    assert not RunFilter(min_evaluation=1).matches(replace(run, evaluations=()))
    assert not RunFilter(max_friction=5).matches(replace(run, friction_score=None))


def test_filter_rejects_invalid_bounds() -> None:
    with pytest.raises(ValidationError, match="lower bound"):
        RunFilter(started_from=START, started_to=START - timedelta(seconds=1))
    for score in (-1, 101):
        with pytest.raises(ValidationError, match="minimum evaluation"):
            RunFilter(min_evaluation=score)
    for friction in (0, 6):
        with pytest.raises(ValidationError, match="maximum friction"):
            RunFilter(max_friction=friction)
    with pytest.raises(ValidationError, match="integer"):
        RunFilter(max_friction=True)
