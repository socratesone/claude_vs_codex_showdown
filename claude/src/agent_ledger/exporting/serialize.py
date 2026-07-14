"""Primitive representations shared by both export formats."""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from agent_ledger.domain.models import Run


def iso(value: datetime | None) -> str | None:
    return None if value is None else value.isoformat()


def cost_text(value: Decimal | None) -> str | None:
    return None if value is None else str(value)


def duration_seconds(run: Run) -> int | None:
    duration = run.duration
    return None if duration is None else int(duration.total_seconds())
