"""Pure comparison and aggregate-statistics calculations."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from enum import Enum

from agent_run_ledger.domain import Run, RunStatus, ValidationError

Number = int | float


class GroupBy(str, Enum):
    MODEL = "model"
    PROJECT = "project"
    TASK_TYPE = "task-type"


@dataclass(frozen=True)
class NumericComparison:
    first: Number | None
    second: Number | None
    delta: Number | None


@dataclass(frozen=True)
class RunComparison:
    run_a_id: int
    run_b_id: int
    cost_micros: NumericComparison
    duration_seconds: NumericComparison
    input_tokens: NumericComparison
    output_tokens: NumericComparison
    total_tokens: NumericComparison
    evaluation_score: NumericComparison
    friction_score: NumericComparison
    status_a: RunStatus
    status_b: RunStatus
    status_changed: bool


@dataclass(frozen=True)
class NumericSummary:
    total: Number | None
    average: float | None
    sample_count: int


@dataclass(frozen=True)
class GroupStatistics:
    group: str
    run_count: int
    incomplete_count: int
    succeeded_count: int
    failed_count: int
    cancelled_count: int
    terminal_count: int
    success_rate: float | None
    input_tokens: NumericSummary
    output_tokens: NumericSummary
    total_tokens: NumericSummary
    cost_micros: NumericSummary
    duration_seconds: NumericSummary
    friction_score: NumericSummary
    evaluation_score: NumericSummary


def compare_runs(run_a: Run, run_b: Run) -> RunComparison:
    if run_a.id is None or run_b.id is None:
        raise ValidationError("only persisted runs can be compared")
    return RunComparison(
        run_a_id=run_a.id,
        run_b_id=run_b.id,
        cost_micros=_compare(run_a.cost_micros, run_b.cost_micros),
        duration_seconds=_compare(run_a.duration_seconds, run_b.duration_seconds),
        input_tokens=_compare(run_a.input_tokens, run_b.input_tokens),
        output_tokens=_compare(run_a.output_tokens, run_b.output_tokens),
        total_tokens=_compare(run_a.total_tokens, run_b.total_tokens),
        evaluation_score=_compare(run_a.evaluation_score, run_b.evaluation_score),
        friction_score=_compare(run_a.friction_score, run_b.friction_score),
        status_a=run_a.status,
        status_b=run_b.status,
        status_changed=run_a.status is not run_b.status,
    )


def aggregate_statistics(runs: Sequence[Run], group_by: GroupBy | str) -> list[GroupStatistics]:
    dimension = GroupBy(group_by)
    grouped: dict[str, list[Run]] = defaultdict(list)
    for run in runs:
        grouped[_group_value(run, dimension)].append(run)
    return [
        _statistics_for_group(group, grouped[group])
        for group in sorted(grouped, key=lambda value: (value.casefold(), value))
    ]


def _compare(first: Number | None, second: Number | None) -> NumericComparison:
    delta = None if first is None or second is None else second - first
    return NumericComparison(first=first, second=second, delta=delta)


def _group_value(run: Run, group_by: GroupBy) -> str:
    if group_by is GroupBy.MODEL:
        return run.model
    if group_by is GroupBy.PROJECT:
        return run.project
    return run.task_type


def _statistics_for_group(group: str, runs: Sequence[Run]) -> GroupStatistics:
    incomplete = sum(run.status is RunStatus.INCOMPLETE for run in runs)
    succeeded = sum(run.status is RunStatus.SUCCEEDED for run in runs)
    failed = sum(run.status is RunStatus.FAILED for run in runs)
    cancelled = sum(run.status is RunStatus.CANCELLED for run in runs)
    terminal = succeeded + failed + cancelled
    return GroupStatistics(
        group=group,
        run_count=len(runs),
        incomplete_count=incomplete,
        succeeded_count=succeeded,
        failed_count=failed,
        cancelled_count=cancelled,
        terminal_count=terminal,
        success_rate=None if terminal == 0 else succeeded / terminal,
        input_tokens=_summarize(run.input_tokens for run in runs),
        output_tokens=_summarize(run.output_tokens for run in runs),
        total_tokens=_summarize(run.total_tokens for run in runs),
        cost_micros=_summarize(run.cost_micros for run in runs),
        duration_seconds=_summarize(run.duration_seconds for run in runs),
        friction_score=_summarize(run.friction_score for run in runs),
        evaluation_score=_summarize(run.evaluation_score for run in runs),
    )


def _summarize(values: Iterable[Number | None]) -> NumericSummary:
    known = [value for value in values if value is not None]
    if not known:
        return NumericSummary(total=None, average=None, sample_count=0)
    total = sum(known)
    return NumericSummary(total=total, average=total / len(known), sample_count=len(known))
