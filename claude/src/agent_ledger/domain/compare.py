"""Pure comparison of two run bundles. Delta convention: B minus A."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from agent_ledger.domain.models import Run, RunBundle
from agent_ledger.domain.stats import eval_average


@dataclass(frozen=True)
class FieldDiff:
    name: str
    a: str | None
    b: str | None

    @property
    def differs(self) -> bool:
        return self.a != self.b


@dataclass(frozen=True)
class MetricDiff:
    name: str
    a: object
    b: object
    delta: object
    pct: float | None
    direction: str | None
    eval_counts: tuple[int, int] | None = None

    @property
    def differs(self) -> bool:
        return self.a != self.b


@dataclass(frozen=True)
class RunComparison:
    run_a_id: int
    run_b_id: int
    fields: list[FieldDiff]
    metrics: list[MetricDiff]


def compare_runs(a: RunBundle, b: RunBundle) -> RunComparison:
    return RunComparison(
        run_a_id=a.run.id,
        run_b_id=b.run.id,
        fields=_field_diffs(a.run, b.run),
        metrics=_metric_diffs(a, b),
    )


def _field_diffs(a: Run, b: Run) -> list[FieldDiff]:
    return [
        FieldDiff("project", a.project, b.project),
        FieldDiff("agent", a.agent, b.agent),
        FieldDiff("task type", a.task_type, b.task_type),
        FieldDiff("status", a.status.value, b.status.value),
    ]


def _metric_diffs(a: RunBundle, b: RunBundle) -> list[MetricDiff]:
    return [
        _metric("duration", a.run.duration, b.run.duration),
        _metric("cost", a.run.cost, b.run.cost),
        _metric("input tokens", a.run.input_tokens, b.run.input_tokens),
        _metric("output tokens", a.run.output_tokens, b.run.output_tokens),
        _metric("total tokens", _total_tokens(a.run), _total_tokens(b.run)),
        _metric(
            "eval score",
            eval_average(a.evaluations),
            eval_average(b.evaluations),
            direction_rule=_higher_is_better,
            with_pct=False,
            eval_counts=(len(a.evaluations), len(b.evaluations)),
        ),
        _metric(
            "friction",
            a.run.friction,
            b.run.friction,
            direction_rule=_higher_is_worse,
            with_pct=False,
        ),
    ]


def _metric(
    name: str,
    a: object,
    b: object,
    *,
    direction_rule: Callable[[object], str] | None = None,
    with_pct: bool = True,
    eval_counts: tuple[int, int] | None = None,
) -> MetricDiff:
    delta = b - a if a is not None and b is not None else None
    pct = _pct(a, delta) if with_pct else None
    direction = direction_rule(delta) if direction_rule and delta else None
    return MetricDiff(name, a, b, delta, pct, direction, eval_counts)


def _pct(a: object, delta: object) -> float | None:
    if delta is None or not a:
        return None
    return float(delta / a * 100)


def _total_tokens(run: Run) -> int | None:
    if run.input_tokens is None or run.output_tokens is None:
        return None
    return run.input_tokens + run.output_tokens


def _higher_is_better(delta: object) -> str:
    return "better" if delta > 0 else "worse"


def _higher_is_worse(delta: object) -> str:
    return "worse" if delta > 0 else "better"
