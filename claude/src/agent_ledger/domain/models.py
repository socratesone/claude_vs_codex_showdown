from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from enum import Enum

from agent_ledger.domain.errors import InvalidTransitionError, ValidationError
from agent_ledger.domain.validation import (
    aware_utc,
    coerce_enum,
    optional_aware_utc,
    optional_cost,
    optional_int,
    optional_text,
    required_score,
    required_text,
)


class Status(str, Enum):
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"
    INCOMPLETE = "incomplete"


FINISHED_STATUSES = frozenset(
    {Status.SUCCEEDED, Status.FAILED, Status.CANCELLED, Status.INCOMPLETE}
)


class NoteKind(str, Enum):
    NOTE = "note"
    ERROR = "error"


@dataclass
class Run:
    project: str
    agent: str
    task: str
    started_at: datetime
    task_type: str | None = None
    status: Status = Status.RUNNING
    completed_at: datetime | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost: Decimal | None = None
    friction: int | None = None
    id: int | None = None

    def __post_init__(self) -> None:
        self.validate()

    def validate(self) -> None:
        self.project = required_text(self.project, "project")
        self.agent = required_text(self.agent, "agent")
        self.task = required_text(self.task, "task")
        self.task_type = optional_text(self.task_type, "task_type")
        self.status = coerce_enum(Status, self.status, "status")
        self.started_at = aware_utc(self.started_at, "started_at")
        self.completed_at = optional_aware_utc(self.completed_at, "completed_at")
        self.input_tokens = optional_int(self.input_tokens, "input_tokens", minimum=0)
        self.output_tokens = optional_int(self.output_tokens, "output_tokens", minimum=0)
        self.cost = optional_cost(self.cost)
        self.friction = optional_int(self.friction, "friction", minimum=1, maximum=5)
        self._validate_lifecycle()

    @property
    def is_finished(self) -> bool:
        return self.status in FINISHED_STATUSES

    @property
    def duration(self) -> timedelta | None:
        if self.completed_at is None:
            return None
        return self.completed_at - self.started_at

    def finish(self, status: Status, completed_at: datetime, *, force: bool = False) -> None:
        status = coerce_enum(Status, status, "status")
        if status not in FINISHED_STATUSES:
            raise ValidationError(f"cannot finish a run with status {status.value!r}")
        if self.is_finished and not force:
            raise InvalidTransitionError(
                f"run {self.id} is already finished as {self.status.value!r}; "
                "pass force to overwrite"
            )
        self.completed_at = self._checked_completion(completed_at)
        self.status = status

    def _validate_lifecycle(self) -> None:
        if self.is_finished and self.completed_at is None:
            raise ValidationError(f"status {self.status.value!r} requires completed_at")
        if not self.is_finished and self.completed_at is not None:
            raise ValidationError("completed_at requires a finished status")
        if self.completed_at is not None:
            self.completed_at = self._checked_completion(self.completed_at)

    def _checked_completion(self, value: object) -> datetime:
        completed = aware_utc(value, "completed_at")
        if completed < self.started_at:
            raise ValidationError("completed_at must not be earlier than started_at")
        return completed


@dataclass
class Evaluation:
    run_id: int
    evaluator: str
    score: int
    created_at: datetime
    criteria: str | None = None
    notes: str | None = None
    id: int | None = None

    def __post_init__(self) -> None:
        self.evaluator = required_text(self.evaluator, "evaluator")
        self.score = required_score(self.score)
        self.created_at = aware_utc(self.created_at, "created_at")
        self.criteria = optional_text(self.criteria, "criteria")
        self.notes = optional_text(self.notes, "notes")


@dataclass
class Note:
    run_id: int
    kind: NoteKind
    text: str
    created_at: datetime
    id: int | None = None

    def __post_init__(self) -> None:
        self.kind = coerce_enum(NoteKind, self.kind, "note kind")
        self.text = required_text(self.text, "text")
        self.created_at = aware_utc(self.created_at, "created_at")


@dataclass
class Artifact:
    run_id: int
    path: str
    created_at: datetime
    id: int | None = None

    def __post_init__(self) -> None:
        self.path = required_text(self.path, "path")
        self.created_at = aware_utc(self.created_at, "created_at")


@dataclass
class RunBundle:
    """A run together with everything recorded against it (read-side aggregate)."""

    run: Run
    evaluations: list[Evaluation] = field(default_factory=list)
    notes: list[Note] = field(default_factory=list)
    artifacts: list[Artifact] = field(default_factory=list)
