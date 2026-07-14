"""Use-case behavior: services orchestrate repo + domain rules, against real SQLite."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from agent_ledger import services
from agent_ledger.domain.errors import (
    InvalidTransitionError,
    NotFoundError,
    ValidationError,
)
from agent_ledger.domain.filters import RunFilter
from agent_ledger.domain.models import NoteKind, Status

T0 = datetime(2026, 7, 1, 12, 0, 0, tzinfo=timezone.utc)
T1 = T0 + timedelta(minutes=30)


def create(repo, **overrides):
    fields = dict(project="ledger", agent="claude-x", task="build the exporter", started_at=T0)
    fields.update(overrides)
    return services.create_run(repo, **fields)


class TestCreateRun:
    def test_created_run_is_persisted_with_an_id(self, repo):
        run = create(repo, task_type="feature", cost=Decimal("0.10"))
        loaded = repo.get_run(run.id)
        assert loaded == run
        assert loaded.task_type == "feature"

    def test_started_at_defaults_to_now_in_utc(self, repo):
        run = services.create_run(repo, project="p", agent="a", task="t")
        assert run.started_at.tzinfo == timezone.utc
        assert abs(run.started_at - datetime.now(timezone.utc)) < timedelta(seconds=5)

    def test_invalid_fields_are_rejected_before_persisting(self, repo):
        with pytest.raises(ValidationError):
            create(repo, friction=9)
        assert repo.list_runs(RunFilter()) == []


class TestFinishRun:
    def test_finish_marks_and_persists(self, repo):
        run = create(repo)
        services.finish_run(repo, run.id, Status.SUCCEEDED, completed_at=T1)
        loaded = repo.get_run(run.id)
        assert loaded.status is Status.SUCCEEDED
        assert loaded.completed_at == T1

    def test_completed_at_defaults_to_now(self, repo):
        run = create(repo, started_at=datetime.now(timezone.utc) - timedelta(minutes=1))
        finished = services.finish_run(repo, run.id, Status.FAILED)
        assert abs(finished.completed_at - datetime.now(timezone.utc)) < timedelta(seconds=5)

    def test_finish_time_metrics_are_applied_and_persisted(self, repo):
        run = create(repo)
        services.finish_run(
            repo,
            run.id,
            Status.SUCCEEDED,
            completed_at=T1,
            cost=Decimal("1.07"),
            input_tokens=12_000,
            output_tokens=3_500,
            friction=2,
        )
        loaded = repo.get_run(run.id)
        assert (loaded.cost, loaded.input_tokens, loaded.output_tokens, loaded.friction) == (
            Decimal("1.07"),
            12_000,
            3_500,
            2,
        )

    def test_invalid_finish_time_metric_persists_nothing(self, repo):
        run = create(repo)
        with pytest.raises(ValidationError):
            services.finish_run(repo, run.id, Status.SUCCEEDED, completed_at=T1, friction=9)
        assert repo.get_run(run.id).status is Status.RUNNING

    def test_finishing_a_missing_run_raises_not_found(self, repo):
        with pytest.raises(NotFoundError, match="999"):
            services.finish_run(repo, 999, Status.SUCCEEDED)

    def test_refinishing_without_force_raises_and_persists_nothing(self, repo):
        run = create(repo)
        services.finish_run(repo, run.id, Status.SUCCEEDED, completed_at=T1)
        with pytest.raises(InvalidTransitionError):
            services.finish_run(repo, run.id, Status.FAILED, completed_at=T1)
        assert repo.get_run(run.id).status is Status.SUCCEEDED

    def test_force_refinish_overwrites_and_persists(self, repo):
        run = create(repo)
        services.finish_run(repo, run.id, Status.FAILED, completed_at=T1)
        services.finish_run(
            repo, run.id, Status.SUCCEEDED, completed_at=T1 + timedelta(minutes=5), force=True
        )
        loaded = repo.get_run(run.id)
        assert loaded.status is Status.SUCCEEDED
        assert loaded.completed_at == T1 + timedelta(minutes=5)

    def test_failing_with_error_text_records_an_error_note(self, repo):
        run = create(repo)
        services.finish_run(
            repo, run.id, Status.FAILED, completed_at=T1, error="rate limit after 40m"
        )
        notes = repo.notes_for(run.id)
        assert len(notes) == 1
        assert notes[0].kind is NoteKind.ERROR
        assert notes[0].text == "rate limit after 40m"


class TestUpdateRun:
    def test_partial_update_leaves_other_fields_alone(self, repo):
        run = create(repo, cost=Decimal("0.10"), friction=3)
        services.update_run(repo, run.id, cost=Decimal("0.42"))
        loaded = repo.get_run(run.id)
        assert loaded.cost == Decimal("0.42")
        assert loaded.friction == 3
        assert loaded.task == "build the exporter"

    def test_updating_nothing_is_an_error(self, repo):
        run = create(repo)
        with pytest.raises(ValidationError, match="nothing to update"):
            services.update_run(repo, run.id)

    def test_empty_task_type_clears_the_field(self, repo):
        run = create(repo, task_type="feature")
        services.update_run(repo, run.id, task_type="")
        assert repo.get_run(run.id).task_type is None

    def test_updating_a_missing_run_raises_not_found(self, repo):
        with pytest.raises(NotFoundError):
            services.update_run(repo, 999, cost=Decimal("1"))

    def test_unknown_fields_are_rejected_as_a_domain_error(self, repo):
        run = create(repo)
        with pytest.raises(ValidationError, match="status"):
            services.update_run(repo, run.id, status="succeeded")

    def test_moving_start_past_completion_is_rejected_and_not_persisted(self, repo):
        run = create(repo)
        services.finish_run(repo, run.id, Status.SUCCEEDED, completed_at=T1)
        with pytest.raises(ValidationError, match="completed_at"):
            services.update_run(repo, run.id, started_at=T1 + timedelta(minutes=1))
        assert repo.get_run(run.id).started_at == T0

    def test_invalid_value_is_rejected_by_domain_rules(self, repo):
        run = create(repo)
        with pytest.raises(ValidationError, match="friction"):
            services.update_run(repo, run.id, friction=0)


class TestAttachments:
    def test_evaluation_defaults_created_at_and_persists(self, repo):
        run = create(repo)
        evaluation = services.add_evaluation(
            repo, run.id, evaluator="rubric-v2", score=87, criteria="correctness"
        )
        assert repo.evaluations_for(run.id) == [evaluation]
        assert abs(evaluation.created_at - datetime.now(timezone.utc)) < timedelta(seconds=5)

    def test_multiple_evaluations_per_run_are_supported(self, repo):
        run = create(repo)
        services.add_evaluation(repo, run.id, evaluator="rubric-v2", score=87)
        services.add_evaluation(repo, run.id, evaluator="human", score=70)
        services.add_evaluation(repo, run.id, evaluator="rubric-v2", score=91)
        assert [e.score for e in repo.evaluations_for(run.id)] == [87, 70, 91]

    def test_note_defaults_to_note_kind(self, repo):
        run = create(repo)
        note = services.add_note(repo, run.id, "had to restart the agent")
        assert note.kind is NoteKind.NOTE

    def test_error_notes_use_error_kind(self, repo):
        run = create(repo)
        note = services.add_note(repo, run.id, "TypeError in exporter", kind=NoteKind.ERROR)
        assert repo.notes_for(run.id)[0].kind is NoteKind.ERROR
        assert note.text == "TypeError in exporter"

    def test_artifact_path_is_attached_verbatim(self, repo):
        run = create(repo)
        services.add_artifact(repo, run.id, "./transcripts/run1.json")
        assert repo.artifacts_for(run.id)[0].path == "./transcripts/run1.json"

    @pytest.mark.parametrize(
        "attach",
        [
            lambda repo: services.add_evaluation(repo, 999, evaluator="x", score=1),
            lambda repo: services.add_note(repo, 999, "text"),
            lambda repo: services.add_artifact(repo, 999, "path"),
        ],
    )
    def test_attaching_to_a_missing_run_raises_not_found(self, repo, attach):
        with pytest.raises(NotFoundError, match="999"):
            attach(repo)


class TestBundles:
    def test_bundle_assembles_all_children(self, repo):
        run = create(repo)
        services.add_evaluation(repo, run.id, evaluator="rubric-v2", score=87)
        services.add_note(repo, run.id, "note one")
        services.add_artifact(repo, run.id, "./a.json")
        bundle = services.get_bundle(repo, run.id)
        assert bundle.run == repo.get_run(run.id)
        assert [e.score for e in bundle.evaluations] == [87]
        assert [n.text for n in bundle.notes] == ["note one"]
        assert [a.path for a in bundle.artifacts] == ["./a.json"]

    def test_bundle_for_missing_run_raises_not_found(self, repo):
        with pytest.raises(NotFoundError):
            services.get_bundle(repo, 999)

    def test_list_bundles_applies_the_filter_and_attaches_children(self, repo):
        kept = create(repo, project="alpha")
        create(repo, project="beta")
        services.add_note(repo, kept.id, "only mine")
        bundles = services.list_bundles(repo, RunFilter(project="alpha"))
        assert [b.run.id for b in bundles] == [kept.id]
        assert [n.text for n in bundles[0].notes] == ["only mine"]
