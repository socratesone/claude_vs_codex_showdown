from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from agent_ledger.domain.models import Evaluation, RunBundle, Status
from agent_ledger.domain.stats import aggregate
from agent_ledger.reporting.stats_view import render_stats

T0 = datetime(2026, 7, 1, 12, 0, 0, tzinfo=timezone.utc)


def test_no_groups_says_so():
    assert render_stats([]) == "No runs match."


@pytest.fixture
def rendered(make_run):
    def finished(minutes, status=Status.SUCCEEDED, **overrides):
        return make_run(status=status, completed_at=T0 + timedelta(minutes=minutes), **overrides)

    def evaluated(run, *scores):
        evals = [
            Evaluation(run_id=1, evaluator=f"e{i}", score=s, created_at=T0)
            for i, s in enumerate(scores)
        ]
        return RunBundle(run=run, evaluations=evals)

    bundles = [
        evaluated(finished(10, cost=Decimal("0.1"), friction=2, input_tokens=1000), 80, 90),
        evaluated(finished(20, cost=Decimal("0.2"), friction=3, input_tokens=500), 90),
        RunBundle(run=finished(30, status=Status.FAILED)),
        RunBundle(run=make_run()),  # still running
    ]
    return render_stats(aggregate(bundles, "agent"))


def test_group_row_summarizes_counts_and_rates(rendered):
    header, row = rendered.splitlines()
    for title in ["GROUP", "RUNS", "S/F/C/I/R", "SUCCESS", "AVG COST", "TOT COST", "AVG EVAL"]:
        assert title in header
    assert "claude-x" in row
    assert "2/1/0/0/1" in row
    assert "67%" in row


def test_costs_render_quantized_average_and_exact_total(rendered):
    row = rendered.splitlines()[1]
    assert "0.1500" in row  # average quantized for display
    assert "0.3" in row  # total stays exact

def test_duration_eval_friction_and_tokens(rendered):
    row = rendered.splitlines()[1]
    assert "20m 00s" in row  # mean of 10/20/30-minute finished runs
    assert "87.5 (2)" in row  # mean of run-means over evaluated runs
    assert "2.5 (2)" in row
    assert "1,500" in row


def test_groups_without_finished_runs_show_na(make_run):
    text = render_stats(aggregate([RunBundle(run=make_run())], "agent"))
    row = text.splitlines()[1]
    assert "n/a" in row
    assert "—" in row
