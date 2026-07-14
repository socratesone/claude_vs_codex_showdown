"""Plain-text terminal reports for ledger queries and analysis."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import datetime, timezone
from decimal import Decimal
from enum import Enum

from agent_run_ledger.analysis import GroupStatistics, NumericComparison, RunComparison
from agent_run_ledger.domain import Run

UNAVAILABLE = "N/A"


def render_runs(runs: Sequence[Run]) -> str:
    """Render runs in a deterministic, unstyled table."""
    headers = (
        "ID",
        "PROJECT",
        "MODEL",
        "TASK TYPE",
        "STATUS",
        "STARTED",
        "COMPLETED",
        "TOKENS",
        "COST USD",
        "EVALUATION",
        "FRICTION",
    )
    rows = [
        (
            str(run.id),
            run.project,
            run.model,
            run.task_type,
            _enum_value(run.status),
            _timestamp(run.started_at),
            _optional_timestamp(run.completed_at),
            _number(run.total_tokens),
            _cost(run.cost_micros),
            _number(run.evaluation_score),
            _number(run.friction_score),
        )
        for run in runs
    ]
    return _table(headers, rows)


def render_comparison(comparison: RunComparison) -> str:
    """Render run A, run B, and signed B-minus-A differences."""
    headers = (
        "METRIC",
        f"RUN {comparison.run_a_id}",
        f"RUN {comparison.run_b_id}",
        "B - A",
    )
    rows = [
        _comparison_row("Cost USD", comparison.cost_micros, _cost, _signed_cost),
        _comparison_row("Duration seconds", comparison.duration_seconds, _number, _signed_number),
        _comparison_row("Input tokens", comparison.input_tokens, _number, _signed_number),
        _comparison_row("Output tokens", comparison.output_tokens, _number, _signed_number),
        _comparison_row("Total tokens", comparison.total_tokens, _number, _signed_number),
        _comparison_row("Evaluation score", comparison.evaluation_score, _number, _signed_number),
        _comparison_row("Friction score", comparison.friction_score, _number, _signed_number),
        (
            "Status",
            _enum_value(comparison.status_a),
            _enum_value(comparison.status_b),
            "changed" if comparison.status_changed else "unchanged",
        ),
    ]
    return _table(headers, rows)


def render_statistics(groups: Sequence[GroupStatistics]) -> str:
    """Render grouped statistics with explicit known-value sample counts."""
    headers = (
        "GROUP",
        "RUNS",
        "INCOMPLETE",
        "SUCCEEDED",
        "FAILED",
        "CANCELLED",
        "TERMINAL N",
        "SUCCESS RATE",
        "INPUT TOKENS",
        "INPUT N",
        "OUTPUT TOKENS",
        "OUTPUT N",
        "TOTAL TOKENS",
        "TOTAL N",
        "COST USD",
        "COST N",
        "AVG COST USD",
        "AVG DURATION S",
        "DURATION N",
        "AVG FRICTION",
        "FRICTION N",
        "AVG EVALUATION",
        "EVALUATION N",
    )
    rows = [
        (
            group.group,
            str(group.run_count),
            str(group.incomplete_count),
            str(group.succeeded_count),
            str(group.failed_count),
            str(group.cancelled_count),
            str(group.terminal_count),
            _percentage(group.success_rate),
            _number(group.input_tokens.total),
            str(group.input_tokens.sample_count),
            _number(group.output_tokens.total),
            str(group.output_tokens.sample_count),
            _number(group.total_tokens.total),
            str(group.total_tokens.sample_count),
            _cost(group.cost_micros.total),
            str(group.cost_micros.sample_count),
            _cost(group.cost_micros.average),
            _number(group.duration_seconds.average),
            str(group.duration_seconds.sample_count),
            _number(group.friction_score.average),
            str(group.friction_score.sample_count),
            _number(group.evaluation_score.average),
            str(group.evaluation_score.sample_count),
        )
        for group in groups
    ]
    return _table(headers, rows)


def _comparison_row(
    label: str,
    comparison: NumericComparison,
    format_value: Callable[[object | None], str],
    format_delta: Callable[[object | None], str],
) -> tuple[str, str, str, str]:
    return (
        label,
        format_value(comparison.first),
        format_value(comparison.second),
        format_delta(comparison.delta),
    )


def _table(headers: Sequence[str], rows: Sequence[Sequence[str]]) -> str:
    safe_rows = [tuple(_one_line(value) for value in row) for row in rows]
    widths = [len(header) for header in headers]
    for row in safe_rows:
        for index, value in enumerate(row):
            widths[index] = max(widths[index], len(value))

    def format_row(row: Sequence[str]) -> str:
        return "  ".join(value.ljust(widths[index]) for index, value in enumerate(row)).rstrip()

    separator = "  ".join("-" * width for width in widths)
    return "\n".join((format_row(headers), separator, *(format_row(row) for row in safe_rows)))


def _timestamp(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")


def _optional_timestamp(value: datetime | None) -> str:
    return UNAVAILABLE if value is None else _timestamp(value)


def _enum_value(value: Enum | str) -> str:
    return str(value.value) if isinstance(value, Enum) else value


def _number(value: object | None) -> str:
    if value is None:
        return UNAVAILABLE
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, int):
        return str(value)
    if isinstance(value, (float, Decimal)):
        return _trimmed_decimal(value)
    return str(value)


def _signed_number(value: object | None) -> str:
    if value is None:
        return UNAVAILABLE
    number = _number(value)
    return number if number.startswith("-") else f"+{number}"


def _cost(value: object | None) -> str:
    if value is None:
        return UNAVAILABLE
    micros = Decimal(str(value))
    return f"{micros / Decimal(1_000_000):.6f}"


def _signed_cost(value: object | None) -> str:
    if value is None:
        return UNAVAILABLE
    cost = _cost(value)
    return cost if cost.startswith("-") else f"+{cost}"


def _percentage(value: object | None) -> str:
    if value is None:
        return UNAVAILABLE
    return f"{Decimal(str(value)) * 100:.2f}%"


def _trimmed_decimal(value: float | Decimal) -> str:
    rendered = f"{value:.6f}".rstrip("0").rstrip(".")
    return "0" if rendered in {"", "-0"} else rendered


def _one_line(value: str) -> str:
    return value.replace("\r", "\\r").replace("\n", "\\n")
