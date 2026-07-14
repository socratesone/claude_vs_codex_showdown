from __future__ import annotations

from decimal import Decimal
from typing import Mapping

from agent_ledger.domain.models import Status
from agent_ledger.domain.stats import GroupStats
from agent_ledger.reporting.formatting import (
    DASH,
    format_cost,
    format_count,
    format_duration,
    or_dash,
)
from agent_ledger.reporting.tables import render_table

HEADERS = [
    "GROUP",
    "RUNS",
    "S/F/C/I/R",
    "SUCCESS",
    "AVG COST",
    "TOT COST",
    "AVG DUR",
    "AVG EVAL",
    "FRICTION",
    "TOK IN",
    "TOK OUT",
]

BREAKDOWN_ORDER = (
    Status.SUCCEEDED,
    Status.FAILED,
    Status.CANCELLED,
    Status.INCOMPLETE,
    Status.RUNNING,
)


def render_stats(groups: list[GroupStats]) -> str:
    if not groups:
        return "No runs match."
    return render_table(HEADERS, [_row(g) for g in groups], aligns="lrrrrrrrrrr")


def _row(group: GroupStats) -> list[str]:
    return [
        group.group,
        str(group.run_count),
        _breakdown(group.status_counts),
        "n/a" if group.success_rate is None else f"{group.success_rate:.0%}",
        or_dash(group.avg_cost, _display_cost),
        or_dash(group.total_cost, format_cost),
        or_dash(group.avg_duration, format_duration),
        _scored(group.avg_eval, group.eval_run_count),
        _scored(group.avg_friction, group.friction_count),
        format_count(group.input_tokens_total),
        format_count(group.output_tokens_total),
    ]


def _breakdown(counts: Mapping[Status, int]) -> str:
    return "/".join(str(counts.get(status, 0)) for status in BREAKDOWN_ORDER)


def _scored(average: float | None, count: int) -> str:
    return DASH if average is None else f"{average:.1f} ({count})"


def _display_cost(value: Decimal) -> str:
    return str(value.quantize(Decimal("0.0001")))
