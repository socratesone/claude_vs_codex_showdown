"""Pure statistics: per-run evaluation averaging and grouped aggregates."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from agent_ledger.domain.errors import ValidationError
from agent_ledger.domain.models import Evaluation, RunBundle, Status
from agent_ledger.domain.stats import aggregate, eval_average

T0 = datetime(2026, 7, 1, 12, 0, 0, tzinfo=timezone.utc)


def make_eval(score, **overrides):
    fields = dict(run_id=1, evaluator="rubric-v1", score=score, created_at=T0)
    fields.update(overrides)
    return Evaluation(**fields)


def test_no_evaluations_has_no_average():
    assert eval_average([]) is None


def test_single_evaluation_is_its_own_average():
    assert eval_average([make_eval(87)]) == 87.0


def test_average_is_the_mean_of_all_records():
    evals = [make_eval(80), make_eval(90), make_eval(95)]
    assert eval_average(evals) == pytest.approx(88.333, abs=0.001)


class TestAggregate:
    @pytest.fixture
    def bundle(self, make_run):
        def _bundle(scores=(), **overrides):
            run = make_run(**overrides)
            evals = [make_eval(score) for score in scores]
            return RunBundle(run=run, evaluations=evals)

        return _bundle

    def finished(self, bundle, minutes, **overrides):
        return bundle(
            status=overrides.pop("status", Status.SUCCEEDED),
            completed_at=T0 + timedelta(minutes=minutes),
            **overrides,
        )

    def test_groups_by_agent_sorted_by_count_then_name(self, bundle):
        bundles = [
            bundle(agent="claude"),
            bundle(agent="claude"),
            bundle(agent="aardvark"),
            bundle(agent="gpt"),
        ]
        groups = aggregate(bundles, "agent")
        assert [(g.group, g.run_count) for g in groups] == [
            ("claude", 2),
            ("aardvark", 1),
            ("gpt", 1),
        ]

    def test_groups_by_project(self, bundle):
        groups = aggregate([bundle(project="alpha"), bundle(project="beta")], "project")
        assert {g.group for g in groups} == {"alpha", "beta"}

    def test_missing_task_type_groups_as_none_placeholder(self, bundle):
        groups = aggregate([bundle(task_type="feature"), bundle()], "task_type")
        assert {g.group for g in groups} == {"feature", "(none)"}

    def test_unknown_group_key_is_rejected(self, bundle):
        with pytest.raises(ValidationError, match="group"):
            aggregate([bundle()], "cost")

    def test_empty_input_aggregates_to_nothing(self):
        assert aggregate([], "agent") == []

    def test_success_rate_counts_only_finished_runs(self, bundle):
        bundles = [
            self.finished(bundle, 10),
            self.finished(bundle, 10),
            self.finished(bundle, 10, status=Status.FAILED),
            bundle(),  # still running: excluded from the denominator
        ]
        (group,) = aggregate(bundles, "agent")
        assert group.success_rate == pytest.approx(2 / 3)
        assert group.status_counts[Status.SUCCEEDED] == 2
        assert group.status_counts[Status.FAILED] == 1
        assert group.status_counts[Status.RUNNING] == 1

    def test_no_finished_runs_means_no_success_rate(self, bundle):
        (group,) = aggregate([bundle(), bundle()], "agent")
        assert group.success_rate is None

    def test_cost_totals_and_averages_stay_exact_decimals(self, bundle):
        bundles = [bundle(cost=Decimal("0.1")), bundle(cost=Decimal("0.2")), bundle()]
        (group,) = aggregate(bundles, "agent")
        assert group.total_cost == Decimal("0.3")
        assert group.avg_cost == Decimal("0.15")

    def test_no_costs_means_no_cost_stats(self, bundle):
        (group,) = aggregate([bundle()], "agent")
        assert group.total_cost is None
        assert group.avg_cost is None

    def test_average_duration_covers_finished_runs_only(self, bundle):
        bundles = [self.finished(bundle, 10), self.finished(bundle, 20), bundle()]
        (group,) = aggregate(bundles, "agent")
        assert group.avg_duration == timedelta(minutes=15)

    def test_eval_average_weighs_runs_equally_not_records(self, bundle):
        bundles = [bundle(scores=(100, 0)), bundle(scores=(80,)), bundle()]
        (group,) = aggregate(bundles, "agent")
        assert group.avg_eval == pytest.approx(65.0)  # pooled mean would be 60.0
        assert group.eval_run_count == 2

    def test_friction_average_skips_unset_values(self, bundle):
        (group,) = aggregate([bundle(friction=2), bundle(friction=5), bundle()], "agent")
        assert group.avg_friction == pytest.approx(3.5)
        assert group.friction_count == 2

    def test_token_totals_treat_missing_as_absent(self, bundle):
        bundles = [bundle(input_tokens=100, output_tokens=10), bundle(input_tokens=50)]
        (group,) = aggregate(bundles, "agent")
        assert group.input_tokens_total == 150
        assert group.output_tokens_total == 10
