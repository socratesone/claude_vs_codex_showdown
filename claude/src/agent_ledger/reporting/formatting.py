"""Scalar formatters shared by the text views. All datetimes are UTC."""
from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal
from typing import Callable, TypeVar

DASH = "—"  # em dash: the "not recorded" marker

T = TypeVar("T")


def format_duration(value: timedelta) -> str:
    total = int(value.total_seconds())
    sign = "-" if total < 0 else ""
    hours, remainder = divmod(abs(total), 3600)
    minutes, seconds = divmod(remainder, 60)
    if hours:
        return f"{sign}{hours}h {minutes:02d}m {seconds:02d}s"
    if minutes:
        return f"{sign}{minutes}m {seconds:02d}s"
    return f"{sign}{seconds}s"


def format_datetime(value: datetime) -> str:
    return value.strftime("%Y-%m-%d %H:%M")


def format_count(value: int) -> str:
    return f"{value:,}"


def format_cost(value: Decimal) -> str:
    return str(value)


def or_dash(value: T | None, formatter: Callable[[T], str]) -> str:
    return DASH if value is None else formatter(value)
