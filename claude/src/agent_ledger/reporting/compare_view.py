"""Renders a RunComparison: '*' flags differing rows so diffs are grep-able."""
from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from agent_ledger.domain.compare import FieldDiff, MetricDiff, RunComparison
from agent_ledger.reporting.formatting import (
    DASH,
    format_cost,
    format_count,
    format_duration,
    or_dash,
)
from agent_ledger.reporting.tables import render_table


def render_comparison(comparison: RunComparison) -> str:
    a, b = comparison.run_a_id, comparison.run_b_id
    header = f"Compare run {a} vs run {b}   (diff = run {b} - run {a})"
    rows = [_field_row(f) for f in comparison.fields]
    rows += [_metric_row(m) for m in comparison.metrics]
    table = render_table(["FIELD", f"RUN {a}", f"RUN {b}", "DIFF"], rows)
    return f"{header}\n\n{table}"


def _field_row(diff: FieldDiff) -> list[str]:
    marker = "* differs" if diff.differs else "same"
    return [diff.name, diff.a or DASH, diff.b or DASH, marker]


def _metric_row(diff: MetricDiff) -> list[str]:
    value_a, value_b = _values(diff)
    return [diff.name, value_a, value_b, _diff_cell(diff)]


def _values(diff: MetricDiff) -> tuple[str, str]:
    if diff.name == "eval score":
        count_a, count_b = diff.eval_counts
        return _eval_value(diff.a, count_a), _eval_value(diff.b, count_b)
    if diff.name == "duration":
        return _duration_value(diff.a), _duration_value(diff.b)
    formatter = _SCALAR_FORMATS[diff.name]
    return or_dash(diff.a, formatter), or_dash(diff.b, formatter)


def _eval_value(average: float | None, count: int) -> str:
    score = DASH if average is None else f"{average:.1f}"
    return f"{score} (n={count})"


def _duration_value(value: timedelta | None) -> str:
    return "(running)" if value is None else format_duration(value)


def _diff_cell(diff: MetricDiff) -> str:
    if not diff.differs:
        return "same"
    if diff.delta is None:
        return "* n/a"
    text = f"* {_DELTA_FORMATS[diff.name](diff.delta)}"
    if diff.pct is not None:
        text += f" ({diff.pct:+.1f}%)"
    if diff.direction:
        text += f" ({diff.direction})"
    return text


def _signed_duration(delta: timedelta) -> str:
    text = format_duration(delta)
    return text if text.startswith("-") else f"+{text}"


def _signed_cost(delta: Decimal) -> str:
    return f"{delta:+}"


def _signed_count(delta: int) -> str:
    return f"{delta:+,}"


_SCALAR_FORMATS = {
    "cost": format_cost,
    "input tokens": format_count,
    "output tokens": format_count,
    "total tokens": format_count,
    "friction": str,
}

_DELTA_FORMATS = {
    "duration": _signed_duration,
    "cost": _signed_cost,
    "input tokens": _signed_count,
    "output tokens": _signed_count,
    "total tokens": _signed_count,
    "eval score": lambda delta: f"{delta:+.1f} pts",
    "friction": _signed_count,
}
