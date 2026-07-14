from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest

from agent_ledger.reporting.formatting import (
    DASH,
    format_cost,
    format_count,
    format_datetime,
    format_duration,
    or_dash,
)


@pytest.mark.parametrize(
    ("seconds", "expected"),
    [
        (0, "0s"),
        (45, "45s"),
        (724, "12m 04s"),
        (3723, "1h 02m 03s"),
        (98100, "27h 15m 00s"),  # hours accumulate past 24
    ],
)
def test_duration_formats(seconds, expected):
    assert format_duration(timedelta(seconds=seconds)) == expected


def test_negative_duration_gets_a_sign():
    assert format_duration(timedelta(seconds=-8)) == "-8s"


def test_datetime_renders_utc_to_the_minute():
    assert format_datetime(datetime(2026, 7, 1, 12, 5, 59, tzinfo=timezone.utc)) == (
        "2026-07-01 12:05"
    )


def test_count_uses_thousands_separators():
    assert format_count(1_450_000) == "1,450,000"


def test_cost_renders_the_exact_decimal_text():
    assert format_cost(Decimal("0.8500")) == "0.8500"


def test_or_dash_formats_present_values_and_dashes_missing_ones():
    assert or_dash(Decimal("1.5"), format_cost) == "1.5"
    assert or_dash(None, format_cost) == DASH
