from __future__ import annotations

from datetime import datetime, timedelta, timezone

from agent_run_ledger.analysis import GroupBy, aggregate_statistics, compare_runs
from agent_run_ledger.domain import Evaluation, Run, RunStatus
from agent_run_ledger.reporting import render_comparison, render_runs, render_statistics

UTC = timezone.utc
START = datetime(2026, 7, 13, 12, tzinfo=UTC)


def _run(
    *,
    run_id: int,
    model: str = "gpt-5",
    status: RunStatus = RunStatus.INCOMPLETE,
    duration: float | None = None,
    input_tokens: int | None = None,
    output_tokens: int | None = None,
    cost_micros: int | None = None,
    friction_score: int | None = None,
    evaluations: tuple[Evaluation, ...] = (),
) -> Run:
    return Run(
        id=run_id,
        project="ledger",
        model=model,
        task_type="coding",
        task="Build it",
        started_at=START,
        completed_at=START + timedelta(seconds=duration) if duration is not None else None,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cost_micros=cost_micros,
        status=status,
        friction_score=friction_score,
        evaluations=evaluations,
    )


def _evaluation(run_id: int, score: int) -> Evaluation:
    return Evaluation(
        id=run_id,
        run_id=run_id,
        evaluator="human",
        criterion="quality",
        score=score,
        notes=None,
        created_at=START,
    )


def test_run_table_distinguishes_zero_from_unavailable() -> None:
    zero = _run(run_id=1, input_tokens=0, output_tokens=0, cost_micros=0)
    missing = _run(run_id=2)

    rendered = render_runs([zero, missing])

    assert "ID" in rendered
    assert "0.000000" in rendered
    assert "N/A" in rendered
    assert "\x1b[" not in rendered
    lines = rendered.splitlines()
    assert lines[2].startswith("1 ")
    assert lines[3].startswith("2 ")


def test_comparison_shows_b_minus_a_and_status_change() -> None:
    run_a = _run(
        run_id=4,
        status=RunStatus.SUCCEEDED,
        duration=10,
        input_tokens=100,
        output_tokens=50,
        cost_micros=1_500_000,
        friction_score=4,
        evaluations=(_evaluation(4, 70),),
    )
    run_b = _run(
        run_id=9,
        status=RunStatus.FAILED,
        duration=15.5,
        input_tokens=130,
        output_tokens=40,
        cost_micros=1_250_000,
        friction_score=2,
        evaluations=(_evaluation(9, 90),),
    )

    rendered = render_comparison(compare_runs(run_a, run_b))

    assert "RUN 4" in rendered
    assert "RUN 9" in rendered
    assert "B - A" in rendered
    assert "-0.250000" in rendered
    assert "+5.5" in rendered
    assert "+30" in rendered
    assert "+20" in rendered
    assert "succeeded" in rendered
    assert "failed" in rendered
    assert "changed" in rendered


def test_comparison_does_not_invent_delta_for_missing_values() -> None:
    comparison = compare_runs(
        _run(run_id=1, input_tokens=0),
        _run(run_id=2, input_tokens=None),
    )

    rendered = render_comparison(comparison)
    input_row = next(line for line in rendered.splitlines() if line.startswith("Input tokens"))
    assert input_row.split()[-2:] == ["N/A", "N/A"]
    assert "unchanged" in rendered


def test_group_statistics_include_denominators_and_per_run_evaluation() -> None:
    runs = [
        _run(
            run_id=1,
            status=RunStatus.SUCCEEDED,
            duration=10,
            input_tokens=10,
            output_tokens=5,
            cost_micros=2_000_000,
            friction_score=2,
            evaluations=(_evaluation(1, 100),),
        ),
        _run(
            run_id=2,
            status=RunStatus.FAILED,
            duration=20,
            input_tokens=None,
            output_tokens=15,
            cost_micros=None,
            friction_score=None,
            evaluations=(
                Evaluation(
                    id=2,
                    run_id=2,
                    evaluator="a",
                    criterion="one",
                    score=0,
                    notes=None,
                    created_at=START,
                ),
                Evaluation(
                    id=3,
                    run_id=2,
                    evaluator="b",
                    criterion="two",
                    score=100,
                    notes=None,
                    created_at=START,
                ),
            ),
        ),
        _run(run_id=3, status=RunStatus.INCOMPLETE),
    ]

    rendered = render_statistics(aggregate_statistics(runs, GroupBy.MODEL))

    assert "TERMINAL N" in rendered
    assert "INPUT N" in rendered
    assert "COST N" in rendered
    assert "EVALUATION N" in rendered
    assert "50.00%" in rendered
    assert "2.000000" in rendered
    assert "75" in rendered  # average of the two run-level means: 100 and 50
    assert "\x1b[" not in rendered


def test_empty_reports_keep_deterministic_headers() -> None:
    assert render_runs([]).splitlines()[:2] == [
        "ID  PROJECT  MODEL  TASK TYPE  STATUS  STARTED  COMPLETED  TOKENS  COST USD  "
        "EVALUATION  FRICTION",
        "--  -------  -----  ---------  ------  -------  ---------  ------  --------  "
        "----------  --------",
    ]
    assert render_statistics([]).startswith("GROUP  RUNS")
