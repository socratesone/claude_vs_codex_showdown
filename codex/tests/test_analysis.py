from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from agent_run_ledger.analysis import GroupBy, aggregate_statistics, compare_runs
from agent_run_ledger.domain import Evaluation, Run, RunStatus, ValidationError

START = datetime(2026, 7, 13, 12, tzinfo=timezone.utc)


def evaluation(run_id: int, score: int, record_id: int) -> Evaluation:
    return Evaluation(
        id=record_id,
        run_id=run_id,
        evaluator=f"evaluator-{record_id}",
        criterion="quality",
        score=score,
        created_at=START,
    )


def run(
    run_id: int | None,
    *,
    project: str = "Ledger",
    model: str = "gpt-5",
    task_type: str = "coding",
    status: RunStatus = RunStatus.INCOMPLETE,
    duration: float | None = None,
    input_tokens: int | None = None,
    output_tokens: int | None = None,
    cost_micros: int | None = None,
    friction: int | None = None,
    evaluations: tuple[Evaluation, ...] = (),
) -> Run:
    completed_at = START + timedelta(seconds=duration) if duration is not None else None
    return Run(
        id=run_id,
        project=project,
        model=model,
        task_type=task_type,
        task="Task",
        started_at=START,
        completed_at=completed_at,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cost_micros=cost_micros,
        status=status,
        friction_score=friction,
        evaluations=evaluations,
    )


def test_compare_reports_values_and_signed_b_minus_a_deltas() -> None:
    first = run(
        1,
        status=RunStatus.SUCCEEDED,
        duration=10,
        input_tokens=100,
        output_tokens=50,
        cost_micros=20_000,
        friction=3,
        evaluations=(evaluation(1, 80, 1),),
    )
    second = run(
        2,
        status=RunStatus.FAILED,
        duration=15,
        input_tokens=90,
        output_tokens=70,
        cost_micros=15_000,
        friction=2,
        evaluations=(evaluation(2, 90, 2), evaluation(2, 100, 3)),
    )
    comparison = compare_runs(first, second)

    assert comparison.run_a_id == 1
    assert comparison.run_b_id == 2
    assert comparison.cost_micros.delta == -5_000
    assert comparison.duration_seconds.delta == 5
    assert comparison.input_tokens.delta == -10
    assert comparison.output_tokens.delta == 20
    assert comparison.total_tokens.delta == 10
    assert comparison.evaluation_score.first == 80
    assert comparison.evaluation_score.second == 95
    assert comparison.evaluation_score.delta == 15
    assert comparison.friction_score.delta == -1
    assert comparison.status_changed


def test_compare_marks_missing_metrics_unavailable_and_requires_ids() -> None:
    first = run(1)
    second = run(2, input_tokens=0, output_tokens=0, friction=1)
    comparison = compare_runs(first, second)
    assert comparison.input_tokens.delta is None
    assert comparison.total_tokens.first is None
    assert comparison.total_tokens.second == 0
    assert comparison.friction_score.delta is None
    assert not comparison.status_changed

    with pytest.raises(ValidationError, match="persisted"):
        compare_runs(run(None), second)


def test_statistics_group_and_weight_each_run_once() -> None:
    runs = [
        run(
            1,
            project="A",
            model="gpt-5",
            task_type="coding",
            status=RunStatus.SUCCEEDED,
            duration=10,
            input_tokens=100,
            output_tokens=50,
            cost_micros=10_000,
            friction=1,
            evaluations=(evaluation(1, 100, 1), evaluation(1, 0, 2)),
        ),
        run(
            2,
            project="A",
            model="gpt-5",
            task_type="research",
            status=RunStatus.FAILED,
            duration=20,
            input_tokens=200,
            output_tokens=None,
            cost_micros=30_000,
            friction=3,
            evaluations=(evaluation(2, 100, 3),),
        ),
        run(
            3,
            project="B",
            model="claude",
            task_type="coding",
            status=RunStatus.CANCELLED,
            duration=30,
        ),
        run(4, project="B", model="claude", task_type="coding"),
    ]
    groups = aggregate_statistics(runs, GroupBy.MODEL)
    assert [group.group for group in groups] == ["claude", "gpt-5"]

    claude = groups[0]
    assert claude.run_count == 2
    assert claude.cancelled_count == 1
    assert claude.incomplete_count == 1
    assert claude.success_rate == 0
    assert claude.duration_seconds.average == 30
    assert claude.cost_micros.sample_count == 0
    assert claude.cost_micros.total is None

    gpt = groups[1]
    assert gpt.succeeded_count == 1
    assert gpt.failed_count == 1
    assert gpt.terminal_count == 2
    assert gpt.success_rate == 0.5
    assert gpt.input_tokens.total == 300
    assert gpt.output_tokens.total == 50
    assert gpt.total_tokens.total == 150
    assert gpt.total_tokens.sample_count == 1
    assert gpt.cost_micros.total == 40_000
    assert gpt.cost_micros.average == 20_000
    assert gpt.friction_score.average == 2
    assert gpt.evaluation_score.average == 75
    assert gpt.evaluation_score.sample_count == 2


def test_statistics_support_every_group_dimension_and_empty_input() -> None:
    runs = [run(1, project="B", model="z", task_type="Research")]
    assert aggregate_statistics(runs, GroupBy.PROJECT)[0].group == "B"
    assert aggregate_statistics(runs, GroupBy.TASK_TYPE)[0].group == "research"
    assert aggregate_statistics([], GroupBy.MODEL) == []
