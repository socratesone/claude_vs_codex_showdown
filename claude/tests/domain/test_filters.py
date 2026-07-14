"""RunFilter is a pure criteria object: it validates its fields and nothing else."""
from datetime import datetime, timedelta, timezone

import pytest

from agent_ledger.domain.errors import ValidationError
from agent_ledger.domain.filters import RunFilter
from agent_ledger.domain.models import Status

T0 = datetime(2026, 7, 1, 12, 0, 0, tzinfo=timezone.utc)


def test_empty_filter_is_valid():
    f = RunFilter()
    assert (f.project, f.agent, f.status, f.task_type, f.since, f.until, f.limit) == (None,) * 7


def test_status_accepts_raw_string():
    assert RunFilter(status="failed").status is Status.FAILED


def test_invalid_status_is_rejected():
    with pytest.raises(ValidationError, match="status"):
        RunFilter(status="flying")


def test_time_bounds_normalize_to_utc():
    ist = timezone(timedelta(hours=5, minutes=30))
    f = RunFilter(since=datetime(2026, 7, 1, 17, 30, tzinfo=ist))
    assert f.since == T0
    assert f.since.tzinfo == timezone.utc


@pytest.mark.parametrize("bound", ["since", "until"])
def test_naive_time_bounds_are_rejected(bound):
    with pytest.raises(ValidationError, match=bound):
        RunFilter(**{bound: datetime(2026, 7, 1)})


@pytest.mark.parametrize("limit", [0, -5, True, "10"])
def test_invalid_limits_are_rejected(limit):
    with pytest.raises(ValidationError, match="limit"):
        RunFilter(limit=limit)


def test_limit_of_one_is_valid():
    assert RunFilter(limit=1).limit == 1
