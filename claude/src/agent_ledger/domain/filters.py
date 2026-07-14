from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from agent_ledger.domain.models import Status
from agent_ledger.domain.validation import coerce_enum, optional_aware_utc, optional_int


@dataclass
class RunFilter:
    """Criteria for selecting runs.

    This is pure data: translating it into a query is the storage layer's job,
    so filter semantics exist in exactly one executable place.
    Time bounds select a half-open window: started_at >= since AND started_at < until.
    """

    project: str | None = None
    agent: str | None = None
    status: Status | None = None
    task_type: str | None = None
    since: datetime | None = None
    until: datetime | None = None
    limit: int | None = None

    def __post_init__(self) -> None:
        self.status = None if self.status is None else coerce_enum(Status, self.status, "status")
        self.since = optional_aware_utc(self.since, "since")
        self.until = optional_aware_utc(self.until, "until")
        self.limit = optional_int(self.limit, "limit", minimum=1)
