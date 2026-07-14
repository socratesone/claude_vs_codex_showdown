"""Comparison of two runs is pure math over bundles; formatting happens elsewhere.

Delta convention: B minus A (the second run relative to the first).
"""
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from agent_ledger.domain.compare import compare_runs
from agent_ledger.domain.models import Evaluation, RunBundle, Status

T0 = datetime(2026, 7, 1, 12, 0, 0, tzinfo=timezone.utc)


@pytest.fixture
def bundle(make_run):
    def _bundle(scores=(), **overrides):
        run = make_run(**overrides)
        run.id = overrides.get("id", 1)
        evals = [
            Evaluation(run_id=run.id, evaluator=f"e{i}", score=s, created_at=T0)
            for i, s in enumerate(scores)
        ]
        return RunBundle(run=run, evaluations=evals)

    return _bundle


def metric(comparison, name):
    return next(m for m in comparison.metrics if m.name == name)


def field(comparison, name):
    return next(f for f in comparison.fields if f.name == name)


class TestIdentityFields:
    def test_differing_and_matching_fields_are_flagged(self, bundle):
        a = bundle(agent="claude-x", task_type="feature")
        b = bundle(agent="gpt-x", task_type="feature", id=2)
        comparison = compare_runs(a, b)
        assert comparison.run_a_id == 1 and comparison.run_b_id == 2
        assert field(comparison, "agent").differs
        assert not field(comparison, "project").differs
        assert not field(comparison, "task type").differs

    def test_status_compares_by_value(self, bundle):
        a = bundle(status=Status.SUCCEEDED, completed_at=T0 + timedelta(minutes=10))
        b = bundle(status=Status.FAILED, completed_at=T0 + timedelta(minutes=10), id=2)
        assert field(compare_runs(a, b), "status").differs

    def test_self_comparison_shows_no_differences(self, bundle):
        a = bundle(
            scores=(80,),
            status=Status.SUCCEEDED,
            completed_at=T0 + timedelta(minutes=10),
            cost=Decimal("0.85"),
            input_tokens=100,
            output_tokens=50,
            friction=2,
        )
        comparison = compare_runs(a, a)
        assert not any(f.differs for f in comparison.fields)
        assert not any(m.differs for m in comparison.metrics)


class TestMetricDeltas:
    def test_cost_delta_and_percent(self, bundle):
        a = bundle(cost=Decimal("0.85"))
        b = bundle(cost=Decimal("1.42"), id=2)
        diff = metric(compare_runs(a, b), "cost")
        assert diff.delta == Decimal("0.57")
        assert diff.pct == pytest.approx(67.06, abs=0.01)
        assert diff.differs

    def test_token_deltas_including_totals(self, bundle):
        a = bundle(input_tokens=120_000, output_tokens=30_000)
        b = bundle(input_tokens=250_000, output_tokens=22_000, id=2)
        comparison = compare_runs(a, b)
        assert metric(comparison, "input tokens").delta == 130_000
        assert metric(comparison, "output tokens").delta == -8_000
        assert metric(comparison, "total tokens").delta == 122_000
        assert metric(comparison, "total tokens").pct == pytest.approx(81.33, abs=0.01)

    def test_duration_delta_and_percent(self, bundle):
        a = bundle(status=Status.SUCCEEDED, completed_at=T0 + timedelta(minutes=12, seconds=4))
        b = bundle(status=Status.FAILED, completed_at=T0 + timedelta(minutes=25, seconds=40), id=2)
        diff = metric(compare_runs(a, b), "duration")
        assert diff.delta == timedelta(minutes=13, seconds=36)
        assert diff.pct == pytest.approx(112.7, abs=0.1)

    def test_zero_base_yields_delta_but_no_percent(self, bundle):
        a = bundle(cost=Decimal("0"))
        b = bundle(cost=Decimal("1.00"), id=2)
        diff = metric(compare_runs(a, b), "cost")
        assert diff.delta == Decimal("1.00")
        assert diff.pct is None

    def test_missing_side_yields_no_delta_but_still_differs(self, bundle):
        a = bundle()
        b = bundle(cost=Decimal("1.42"), id=2)
        diff = metric(compare_runs(a, b), "cost")
        assert diff.a is None and diff.b == Decimal("1.42")
        assert diff.delta is None and diff.pct is None
        assert diff.differs

    def test_unfinished_run_has_no_duration_side(self, bundle):
        a = bundle()
        b = bundle(status=Status.SUCCEEDED, completed_at=T0 + timedelta(minutes=5), id=2)
        diff = metric(compare_runs(a, b), "duration")
        assert diff.a is None
        assert diff.delta is None

    def test_total_tokens_unknown_when_a_component_is_missing(self, bundle):
        a = bundle(input_tokens=100)
        b = bundle(input_tokens=100, output_tokens=50, id=2)
        diff = metric(compare_runs(a, b), "total tokens")
        assert diff.a is None and diff.b == 150


class TestScoredMetrics:
    def test_eval_scores_average_with_counts_and_direction(self, bundle):
        a = bundle(scores=(80, 85))
        b = bundle(scores=(71,), id=2)
        diff = metric(compare_runs(a, b), "eval score")
        assert diff.a == 82.5 and diff.b == 71.0
        assert diff.delta == -11.5
        assert diff.pct is None
        assert diff.direction == "worse"
        assert diff.eval_counts == (2, 1)

    def test_higher_eval_score_is_better(self, bundle):
        diff = metric(compare_runs(bundle(scores=(70,)), bundle(scores=(90,), id=2)), "eval score")
        assert diff.direction == "better"

    def test_unevaluated_side_has_no_average_but_a_zero_count(self, bundle):
        diff = metric(compare_runs(bundle(), bundle(scores=(90,), id=2)), "eval score")
        assert diff.a is None and diff.eval_counts == (0, 1)
        assert diff.direction is None

    def test_higher_friction_is_worse(self, bundle):
        diff = metric(compare_runs(bundle(friction=2), bundle(friction=4, id=2)), "friction")
        assert diff.delta == 2
        assert diff.direction == "worse"
        assert diff.pct is None

    def test_lower_friction_is_better(self, bundle):
        diff = metric(compare_runs(bundle(friction=4), bundle(friction=1, id=2)), "friction")
        assert diff.direction == "better"

    def test_equal_scores_have_no_direction(self, bundle):
        diff = metric(compare_runs(bundle(friction=3), bundle(friction=3, id=2)), "friction")
        assert diff.delta == 0
        assert diff.direction is None
