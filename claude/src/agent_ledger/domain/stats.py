"""Pure statistics over run bundles: per-run evaluation averaging and grouping."""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal
from typing import Mapping, Sequence

from agent_ledger.domain.errors import ValidationError
from agent_ledger.domain.models import Evaluation, Run, RunBundle, Status

GROUP_KEYS = ("agent", "project", "task_type")
NO_GROUP = "(none)"


def eval_average(evaluations: Sequence[Evaluation]) -> float | None:
    """A run's evaluation score: the mean of all its records, or None if unevaluated."""
    if not evaluations:
        return None
    return sum(e.score for e in evaluations) / len(evaluations)


@dataclass(frozen=True)
class GroupStats:
    group: str
    run_count: int
    status_counts: Mapping[Status, int]
    success_rate: float | None
    total_cost: Decimal | None
    avg_cost: Decimal | None
    avg_duration: timedelta | None
    avg_eval: float | None
    eval_run_count: int
    avg_friction: float | None
    friction_count: int
    input_tokens_total: int
    output_tokens_total: int


def aggregate(bundles: Sequence[RunBundle], key: str) -> list[GroupStats]:
    """Group bundles by one of GROUP_KEYS and summarize each group.

    Averages skip runs where the field is unset; the eval average weighs
    runs equally (mean of per-run means), matching the run-level score.
    """
    if key not in GROUP_KEYS:
        raise ValidationError(f"cannot group by {key!r}; choose one of: {', '.join(GROUP_KEYS)}")
    groups: dict[str, list[RunBundle]] = defaultdict(list)
    for bundle in bundles:
        groups[getattr(bundle.run, key) or NO_GROUP].append(bundle)
    stats = [_group_stats(name, members) for name, members in groups.items()]
    return sorted(stats, key=lambda s: (-s.run_count, s.group))


def _group_stats(name: str, members: list[RunBundle]) -> GroupStats:
    runs = [bundle.run for bundle in members]
    costs = [run.cost for run in runs if run.cost is not None]
    durations = [run.duration for run in runs if run.duration is not None]
    run_eval_means = [
        mean for mean in (eval_average(b.evaluations) for b in members) if mean is not None
    ]
    frictions = [run.friction for run in runs if run.friction is not None]
    return GroupStats(
        group=name,
        run_count=len(runs),
        status_counts=Counter(run.status for run in runs),
        success_rate=_success_rate(runs),
        total_cost=sum(costs, Decimal("0")) if costs else None,
        avg_cost=sum(costs, Decimal("0")) / len(costs) if costs else None,
        avg_duration=sum(durations, timedelta()) / len(durations) if durations else None,
        avg_eval=_mean(run_eval_means),
        eval_run_count=len(run_eval_means),
        avg_friction=_mean(frictions),
        friction_count=len(frictions),
        input_tokens_total=sum(r.input_tokens for r in runs if r.input_tokens is not None),
        output_tokens_total=sum(r.output_tokens for r in runs if r.output_tokens is not None),
    )


def _success_rate(runs: Sequence[Run]) -> float | None:
    finished = [run for run in runs if run.is_finished]
    if not finished:
        return None
    return sum(1 for run in finished if run.status is Status.SUCCEEDED) / len(finished)


def _mean(values: Sequence[float]) -> float | None:
    if not values:
        return None
    return sum(values) / len(values)
