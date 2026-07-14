"""Domain rules for Run: construction validation and the finish lifecycle."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from agent_ledger.domain.errors import InvalidTransitionError, ValidationError
from agent_ledger.domain.models import (
    FINISHED_STATUSES,
    Artifact,
    Evaluation,
    Note,
    NoteKind,
    Run,
    RunBundle,
    Status,
)

T0 = datetime(2026, 7, 1, 12, 0, 0, tzinfo=timezone.utc)
T1 = T0 + timedelta(minutes=30)


def make_run(**overrides):
    fields = dict(project="ledger", agent="claude-x", task="build the exporter", started_at=T0)
    fields.update(overrides)
    return Run(**fields)


class TestRunConstruction:
    def test_minimal_run_gets_running_defaults(self):
        run = make_run()
        assert run.status is Status.RUNNING
        assert run.completed_at is None
        assert run.task_type is None
        assert run.input_tokens is None
        assert run.output_tokens is None
        assert run.cost is None
        assert run.friction is None
        assert run.id is None

    def test_text_fields_are_stripped(self):
        run = make_run(project="  ledger  ", agent=" claude-x ", task=" do it ")
        assert (run.project, run.agent, run.task) == ("ledger", "claude-x", "do it")

    def test_blank_task_type_normalizes_to_none(self):
        assert make_run(task_type="   ").task_type is None

    def test_datetimes_normalize_to_utc(self):
        ist = timezone(timedelta(hours=5, minutes=30))
        run = make_run(started_at=datetime(2026, 7, 1, 17, 30, tzinfo=ist))
        assert run.started_at == T0
        assert run.started_at.tzinfo == timezone.utc

    def test_status_accepts_raw_database_string(self):
        run = make_run(status="succeeded", completed_at=T1)
        assert run.status is Status.SUCCEEDED

    def test_fully_populated_run_is_valid(self):
        run = make_run(
            task_type="feature",
            status=Status.SUCCEEDED,
            completed_at=T1,
            input_tokens=120_000,
            output_tokens=30_000,
            cost=Decimal("0.85"),
            friction=2,
        )
        assert run.cost == Decimal("0.85")
        assert run.friction == 2

    @pytest.mark.parametrize("field", ["project", "agent", "task"])
    @pytest.mark.parametrize("bad", ["", "   ", None])
    def test_required_text_fields_reject_blank(self, field, bad):
        with pytest.raises(ValidationError, match=field):
            make_run(**{field: bad})

    @pytest.mark.parametrize(
        "overrides",
        [
            {"friction": 0},
            {"friction": 6},
            {"friction": "3"},
            {"friction": True},
            {"input_tokens": -1},
            {"output_tokens": -1},
            {"input_tokens": True},
            {"cost": Decimal("-0.01")},
            {"cost": Decimal("NaN")},
            {"cost": Decimal("Infinity")},
            {"cost": 0.5},
            {"status": "flying"},
            {"task_type": 123},
        ],
    )
    def test_invalid_field_values_are_rejected(self, overrides):
        with pytest.raises(ValidationError):
            make_run(**overrides)

    def test_boundary_friction_values_are_valid(self):
        assert make_run(friction=1).friction == 1
        assert make_run(friction=5).friction == 5

    def test_naive_started_at_is_rejected(self):
        with pytest.raises(ValidationError, match="started_at"):
            make_run(started_at=datetime(2026, 7, 1, 12, 0))

    def test_naive_completed_at_is_rejected(self):
        with pytest.raises(ValidationError, match="completed_at"):
            make_run(status=Status.SUCCEEDED, completed_at=datetime(2026, 7, 1, 13, 0))

    def test_completed_before_started_is_rejected(self):
        with pytest.raises(ValidationError, match="completed_at"):
            make_run(status=Status.SUCCEEDED, completed_at=T0 - timedelta(seconds=1))

    def test_finished_status_requires_completed_at(self):
        with pytest.raises(ValidationError, match="completed_at"):
            make_run(status=Status.FAILED)

    def test_completed_at_requires_finished_status(self):
        with pytest.raises(ValidationError, match="finished"):
            make_run(status=Status.RUNNING, completed_at=T1)


class TestRunFinish:
    def test_finish_sets_status_and_completion(self):
        run = make_run()
        run.finish(Status.SUCCEEDED, T1)
        assert run.status is Status.SUCCEEDED
        assert run.completed_at == T1
        assert run.is_finished

    @pytest.mark.parametrize("status", sorted(FINISHED_STATUSES, key=lambda s: s.value))
    def test_every_terminal_status_is_finishable(self, status):
        run = make_run()
        run.finish(status, T1)
        assert run.status is status

    def test_terminal_statuses_are_exactly_the_four_final_states(self):
        assert FINISHED_STATUSES == {
            Status.SUCCEEDED,
            Status.FAILED,
            Status.CANCELLED,
            Status.INCOMPLETE,
        }

    def test_zero_duration_finish_is_valid(self):
        run = make_run()
        run.finish(Status.CANCELLED, T0)
        assert run.duration == timedelta(0)

    def test_finish_with_running_status_is_rejected(self):
        with pytest.raises(ValidationError, match="running"):
            make_run().finish(Status.RUNNING, T1)

    def test_refinishing_raises_and_leaves_run_untouched(self):
        run = make_run(id=3)
        run.finish(Status.SUCCEEDED, T1)
        with pytest.raises(InvalidTransitionError, match="already finished"):
            run.finish(Status.FAILED, T1 + timedelta(minutes=1))
        assert run.status is Status.SUCCEEDED
        assert run.completed_at == T1

    def test_force_refinish_overwrites_status_and_completion(self):
        run = make_run()
        run.finish(Status.FAILED, T1)
        run.finish(Status.SUCCEEDED, T1 + timedelta(minutes=5), force=True)
        assert run.status is Status.SUCCEEDED
        assert run.completed_at == T1 + timedelta(minutes=5)

    def test_completion_before_start_is_rejected_even_with_force(self):
        run = make_run()
        run.finish(Status.SUCCEEDED, T1)
        with pytest.raises(ValidationError, match="completed_at"):
            run.finish(Status.FAILED, T0 - timedelta(minutes=1), force=True)
        assert run.status is Status.SUCCEEDED

    def test_naive_completion_is_rejected_before_any_mutation(self):
        run = make_run()
        with pytest.raises(ValidationError, match="completed_at"):
            run.finish(Status.SUCCEEDED, datetime(2026, 7, 1, 13, 0))
        assert run.status is Status.RUNNING
        assert run.completed_at is None


class TestRunDuration:
    def test_running_run_has_no_duration(self):
        assert make_run().duration is None

    def test_duration_is_completion_minus_start(self):
        run = make_run(status=Status.SUCCEEDED, completed_at=T0 + timedelta(minutes=12, seconds=4))
        assert run.duration == timedelta(minutes=12, seconds=4)


class TestEvaluation:
    def make_eval(self, **overrides):
        fields = dict(run_id=1, evaluator="rubric-v1", score=87, created_at=T0)
        fields.update(overrides)
        return Evaluation(**fields)

    def test_valid_evaluation_normalizes_optional_text(self):
        evaluation = self.make_eval(criteria="  ", notes=None)
        assert evaluation.criteria is None
        assert evaluation.notes is None
        assert evaluation.id is None

    @pytest.mark.parametrize("score", [0, 100])
    def test_boundary_scores_are_valid(self, score):
        assert self.make_eval(score=score).score == score

    @pytest.mark.parametrize("score", [-1, 101, "87", 87.5, True])
    def test_out_of_range_or_non_integer_scores_are_rejected(self, score):
        with pytest.raises(ValidationError, match="score"):
            self.make_eval(score=score)

    def test_blank_evaluator_is_rejected(self):
        with pytest.raises(ValidationError, match="evaluator"):
            self.make_eval(evaluator="  ")

    def test_score_is_required(self):
        with pytest.raises(ValidationError, match="score"):
            self.make_eval(score=None)

    def test_naive_created_at_is_rejected(self):
        with pytest.raises(ValidationError, match="created_at"):
            self.make_eval(created_at=datetime(2026, 7, 1, 12, 0))


class TestNote:
    def test_note_and_error_kinds_construct(self):
        note = Note(run_id=1, kind=NoteKind.NOTE, text="went fine", created_at=T0)
        error = Note(run_id=1, kind="error", text="rate limited", created_at=T0)
        assert note.kind is NoteKind.NOTE
        assert error.kind is NoteKind.ERROR

    def test_invalid_kind_is_rejected(self):
        with pytest.raises(ValidationError, match="kind"):
            Note(run_id=1, kind="warning", text="hm", created_at=T0)

    def test_blank_text_is_rejected(self):
        with pytest.raises(ValidationError, match="text"):
            Note(run_id=1, kind=NoteKind.NOTE, text="   ", created_at=T0)


class TestArtifact:
    def test_path_is_stored_verbatim_without_existence_check(self):
        artifact = Artifact(run_id=1, path="./does/not/exist.json", created_at=T0)
        assert artifact.path == "./does/not/exist.json"

    def test_blank_path_is_rejected(self):
        with pytest.raises(ValidationError, match="path"):
            Artifact(run_id=1, path="", created_at=T0)


class TestRunBundle:
    def test_bundle_defaults_to_empty_children(self):
        bundle = RunBundle(run=make_run())
        assert bundle.evaluations == []
        assert bundle.notes == []
        assert bundle.artifacts == []


class TestRunRevalidation:
    def test_validate_catches_fields_mutated_after_construction(self):
        run = make_run()
        run.friction = 99
        with pytest.raises(ValidationError, match="friction"):
            run.validate()

    def test_validate_catches_start_moved_past_completion(self):
        run = make_run(status=Status.SUCCEEDED, completed_at=T1)
        run.started_at = T1 + timedelta(minutes=1)
        with pytest.raises(ValidationError, match="completed_at"):
            run.validate()
