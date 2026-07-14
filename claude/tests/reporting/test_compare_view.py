"""Comparison rendering: '*' marks differing rows, 'same' marks identical ones."""
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from agent_ledger.domain.compare import compare_runs
from agent_ledger.domain.models import Evaluation, RunBundle, Status
from agent_ledger.reporting.compare_view import render_comparison

T0 = datetime(2026, 7, 1, 12, 0, 0, tzinfo=timezone.utc)


@pytest.fixture
def bundle(make_run):
    def _bundle(run_id=1, scores=(), **overrides):
        run = make_run(**overrides)
        run.id = run_id
        evals = [
            Evaluation(run_id=run_id, evaluator=f"e{i}", score=s, created_at=T0)
            for i, s in enumerate(scores)
        ]
        return RunBundle(run=run, evaluations=evals)

    return _bundle


@pytest.fixture
def rendered(bundle):
    a = bundle(
        run_id=3,
        scores=(80, 85),
        agent="claude-x",
        status=Status.SUCCEEDED,
        completed_at=T0 + timedelta(minutes=12, seconds=4),
        cost=Decimal("0.85"),
        input_tokens=120_000,
        output_tokens=30_000,
        friction=2,
    )
    b = bundle(
        run_id=7,
        scores=(71,),
        agent="gpt-x",
        status=Status.FAILED,
        completed_at=T0 + timedelta(minutes=25, seconds=40),
        cost=Decimal("1.42"),
        input_tokens=250_000,
        output_tokens=22_000,
        friction=4,
    )
    return render_comparison(compare_runs(a, b))


def test_header_states_the_delta_convention(rendered):
    assert "Compare run 3 vs run 7" in rendered
    assert "diff = run 7 - run 3" in rendered


def test_identical_fields_say_same(rendered):
    project_row = next(line for line in rendered.splitlines() if line.startswith("project"))
    assert "same" in project_row


def test_differing_fields_are_starred(rendered):
    agent_row = next(line for line in rendered.splitlines() if line.startswith("agent"))
    assert "* differs" in agent_row


def test_metric_deltas_show_signed_values_and_percent(rendered):
    assert "* +13m 36s (+112.7%)" in rendered
    assert "* +0.57 (+67.1%)" in rendered
    assert "* +130,000 (+108.3%)" in rendered
    assert "* -8,000 (-26.7%)" in rendered


def test_scored_metrics_show_direction_instead_of_percent(rendered):
    assert "* -11.5 pts (worse)" in rendered
    assert "82.5 (n=2)" in rendered and "71.0 (n=1)" in rendered
    assert "* +2 (worse)" in rendered


def test_self_comparison_marks_nothing(bundle):
    a = bundle(run_id=3, scores=(80,), cost=Decimal("1"), friction=3)
    text = render_comparison(compare_runs(a, a))
    assert "*" not in text
    assert "same" in text


def test_missing_side_renders_dash_and_na(bundle):
    text = render_comparison(compare_runs(bundle(run_id=1), bundle(run_id=2, cost=Decimal("1"))))
    cost_row = next(line for line in text.splitlines() if line.startswith("cost"))
    assert "—" in cost_row
    assert "* n/a" in cost_row


def test_unfinished_run_shows_running_for_duration(bundle):
    finished = bundle(run_id=2, status=Status.SUCCEEDED, completed_at=T0 + timedelta(minutes=5))
    text = render_comparison(compare_runs(bundle(run_id=1), finished))
    duration_row = next(line for line in text.splitlines() if line.startswith("duration"))
    assert "(running)" in duration_row
    assert "* n/a" in duration_row


def test_unevaluated_side_shows_zero_count(bundle):
    text = render_comparison(compare_runs(bundle(run_id=1), bundle(run_id=2, scores=(90,))))
    eval_row = next(line for line in text.splitlines() if line.startswith("eval score"))
    assert "— (n=0)" in eval_row
