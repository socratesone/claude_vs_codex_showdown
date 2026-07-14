"""Pure domain model and rules for the Agent Run Ledger."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from enum import Enum

MICROS_PER_USD = 1_000_000


class LedgerError(Exception):
    """Base class for expected ledger failures."""


class ValidationError(LedgerError, ValueError):
    """Raised when domain data violates a ledger rule."""


class RunStatus(str, Enum):
    INCOMPLETE = "incomplete"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"

    @property
    def is_terminal(self) -> bool:
        return self is not RunStatus.INCOMPLETE


class EntryKind(str, Enum):
    NOTE = "note"
    ERROR = "error"


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def normalize_timestamp(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValidationError("timestamps must include a timezone offset")
    return value.astimezone(timezone.utc)


def parse_timestamp(value: str) -> datetime:
    candidate = value.strip()
    if candidate.endswith(("Z", "z")):
        candidate = f"{candidate[:-1]}+00:00"
    try:
        parsed = datetime.fromisoformat(candidate)
    except ValueError as error:
        raise ValidationError(f"invalid ISO 8601 timestamp: {value}") from error
    return normalize_timestamp(parsed)


def format_timestamp(value: datetime) -> str:
    return normalize_timestamp(value).isoformat(timespec="microseconds").replace("+00:00", "Z")


def normalize_task_type(value: str) -> str:
    normalized = " ".join(value.split()).casefold()
    if not normalized:
        raise ValidationError("task type must not be empty")
    return normalized


def usd_to_micros(value: Decimal | str) -> int:
    try:
        amount = value if isinstance(value, Decimal) else Decimal(value)
    except InvalidOperation as error:
        raise ValidationError("cost must be a decimal USD amount") from error
    if not amount.is_finite():
        raise ValidationError("cost must be finite")
    if amount < 0:
        raise ValidationError("cost must not be negative")
    exponent = amount.as_tuple().exponent
    if not isinstance(exponent, int) or exponent < -6:
        raise ValidationError("cost accepts at most six fractional digits")
    return int(amount * MICROS_PER_USD)


def micros_to_usd(value: int) -> Decimal:
    _validate_nonnegative_integer("cost", value)
    return Decimal(value) / Decimal(MICROS_PER_USD)


def format_cost_micros(value: int) -> str:
    return f"{micros_to_usd(value):.6f}"


def _required_text(name: str, value: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValidationError(f"{name} must not be empty")
    return cleaned


def _optional_text(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


def _validate_identifier(name: str, value: int | None) -> None:
    if value is not None and (isinstance(value, bool) or value < 1):
        raise ValidationError(f"{name} must be a positive integer")


def _validate_nonnegative_integer(name: str, value: int) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValidationError(f"{name} must be a nonnegative integer")


def _validate_optional_nonnegative_integer(name: str, value: int | None) -> None:
    if value is not None:
        _validate_nonnegative_integer(name, value)


@dataclass(frozen=True, kw_only=True)
class Evaluation:
    id: int | None
    run_id: int
    evaluator: str
    criterion: str
    score: int
    created_at: datetime
    notes: str | None = None

    def __post_init__(self) -> None:
        _validate_identifier("evaluation id", self.id)
        _validate_identifier("run id", self.run_id)
        if isinstance(self.score, bool) or not isinstance(self.score, int):
            raise ValidationError("evaluation score must be an integer")
        if not 0 <= self.score <= 100:
            raise ValidationError("evaluation score must be between 0 and 100")
        object.__setattr__(self, "evaluator", _required_text("evaluator", self.evaluator))
        object.__setattr__(self, "criterion", _required_text("criterion", self.criterion))
        object.__setattr__(self, "notes", _optional_text(self.notes))
        object.__setattr__(self, "created_at", normalize_timestamp(self.created_at))


@dataclass(frozen=True, kw_only=True)
class RunEntry:
    id: int | None
    run_id: int
    kind: EntryKind
    text: str
    created_at: datetime

    def __post_init__(self) -> None:
        _validate_identifier("entry id", self.id)
        _validate_identifier("run id", self.run_id)
        object.__setattr__(self, "kind", EntryKind(self.kind))
        object.__setattr__(self, "text", _required_text("entry text", self.text))
        object.__setattr__(self, "created_at", normalize_timestamp(self.created_at))


@dataclass(frozen=True, kw_only=True)
class Artifact:
    id: int | None
    run_id: int
    path: str
    created_at: datetime

    def __post_init__(self) -> None:
        _validate_identifier("artifact id", self.id)
        _validate_identifier("run id", self.run_id)
        object.__setattr__(self, "path", _required_text("artifact path", self.path))
        object.__setattr__(self, "created_at", normalize_timestamp(self.created_at))


class Unset:
    """Sentinel type distinguishing an omitted patch value from an explicit null."""

    __slots__ = ()


UNSET = Unset()


@dataclass(frozen=True, kw_only=True)
class RunPatch:
    project: str | Unset = UNSET
    model: str | Unset = UNSET
    task_type: str | Unset = UNSET
    task: str | Unset = UNSET
    started_at: datetime | Unset = UNSET
    completed_at: datetime | Unset = UNSET
    input_tokens: int | None | Unset = UNSET
    output_tokens: int | None | Unset = UNSET
    cost_micros: int | None | Unset = UNSET
    friction_score: int | None | Unset = UNSET


@dataclass(frozen=True, kw_only=True)
class Run:
    id: int | None
    project: str
    model: str
    task_type: str
    task: str
    started_at: datetime
    completed_at: datetime | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost_micros: int | None = None
    status: RunStatus = RunStatus.INCOMPLETE
    friction_score: int | None = None
    evaluations: tuple[Evaluation, ...] = ()
    entries: tuple[RunEntry, ...] = ()
    artifacts: tuple[Artifact, ...] = ()

    def __post_init__(self) -> None:
        _validate_identifier("run id", self.id)
        object.__setattr__(self, "project", _required_text("project", self.project))
        object.__setattr__(self, "model", _required_text("model", self.model))
        object.__setattr__(self, "task_type", normalize_task_type(self.task_type))
        object.__setattr__(self, "task", _required_text("task", self.task))
        object.__setattr__(self, "status", RunStatus(self.status))
        object.__setattr__(self, "started_at", normalize_timestamp(self.started_at))
        if self.completed_at is not None:
            object.__setattr__(self, "completed_at", normalize_timestamp(self.completed_at))

        _validate_optional_nonnegative_integer("input tokens", self.input_tokens)
        _validate_optional_nonnegative_integer("output tokens", self.output_tokens)
        _validate_optional_nonnegative_integer("cost", self.cost_micros)
        if self.friction_score is not None:
            if isinstance(self.friction_score, bool) or not isinstance(self.friction_score, int):
                raise ValidationError("friction score must be an integer")
            if not 1 <= self.friction_score <= 5:
                raise ValidationError("friction score must be between 1 and 5")

        if self.status.is_terminal and self.completed_at is None:
            raise ValidationError("terminal runs require a completion timestamp")
        if not self.status.is_terminal and self.completed_at is not None:
            raise ValidationError("incomplete runs cannot have a completion timestamp")
        if self.completed_at is not None and self.completed_at < self.started_at:
            raise ValidationError("completion timestamp cannot precede start timestamp")

        if self.id is not None:
            has_foreign_child = (
                any(child.run_id != self.id for child in self.evaluations)
                or any(child.run_id != self.id for child in self.entries)
                or any(child.run_id != self.id for child in self.artifacts)
            )
            if has_foreign_child:
                raise ValidationError("child records must belong to their run")

    @property
    def evaluation_score(self) -> float | None:
        if not self.evaluations:
            return None
        return sum(item.score for item in self.evaluations) / len(self.evaluations)

    @property
    def duration_seconds(self) -> float | None:
        if self.completed_at is None:
            return None
        return (self.completed_at - self.started_at).total_seconds()

    @property
    def total_tokens(self) -> int | None:
        if self.input_tokens is None or self.output_tokens is None:
            return None
        return self.input_tokens + self.output_tokens

    def transition(self, status: RunStatus, completed_at: datetime) -> Run:
        target = RunStatus(status)
        if not target.is_terminal:
            raise ValidationError("a run cannot be reopened in schema version 1")
        if self.status.is_terminal:
            if self.status is target:
                return self
            raise ValidationError(
                f"run is terminal with status {self.status.value}; outcome cannot change"
            )
        return replace(self, status=target, completed_at=normalize_timestamp(completed_at))

    def apply_patch(self, patch: RunPatch) -> Run:
        return replace(
            self,
            project=self.project if isinstance(patch.project, Unset) else patch.project,
            model=self.model if isinstance(patch.model, Unset) else patch.model,
            task_type=(self.task_type if isinstance(patch.task_type, Unset) else patch.task_type),
            task=self.task if isinstance(patch.task, Unset) else patch.task,
            started_at=(
                self.started_at if isinstance(patch.started_at, Unset) else patch.started_at
            ),
            completed_at=(
                self.completed_at if isinstance(patch.completed_at, Unset) else patch.completed_at
            ),
            input_tokens=(
                self.input_tokens if isinstance(patch.input_tokens, Unset) else patch.input_tokens
            ),
            output_tokens=(
                self.output_tokens
                if isinstance(patch.output_tokens, Unset)
                else patch.output_tokens
            ),
            cost_micros=(
                self.cost_micros if isinstance(patch.cost_micros, Unset) else patch.cost_micros
            ),
            friction_score=(
                self.friction_score
                if isinstance(patch.friction_score, Unset)
                else patch.friction_score
            ),
        )


@dataclass(frozen=True, kw_only=True)
class RunFilter:
    project: str | None = None
    model: str | None = None
    task_type: str | None = None
    status: RunStatus | None = None
    started_from: datetime | None = None
    started_to: datetime | None = None
    min_evaluation: float | None = None
    max_friction: int | None = None

    def __post_init__(self) -> None:
        if self.project is not None:
            object.__setattr__(self, "project", _required_text("project filter", self.project))
        if self.model is not None:
            object.__setattr__(self, "model", _required_text("model filter", self.model))
        if self.task_type is not None:
            object.__setattr__(self, "task_type", normalize_task_type(self.task_type))
        if self.status is not None:
            object.__setattr__(self, "status", RunStatus(self.status))
        if self.started_from is not None:
            object.__setattr__(self, "started_from", normalize_timestamp(self.started_from))
        if self.started_to is not None:
            object.__setattr__(self, "started_to", normalize_timestamp(self.started_to))
        if (
            self.started_from is not None
            and self.started_to is not None
            and self.started_from > self.started_to
        ):
            raise ValidationError("start range lower bound cannot exceed upper bound")
        if self.min_evaluation is not None and not 0 <= self.min_evaluation <= 100:
            raise ValidationError("minimum evaluation must be between 0 and 100")
        if self.max_friction is not None:
            if isinstance(self.max_friction, bool) or not isinstance(self.max_friction, int):
                raise ValidationError("maximum friction must be an integer")
            if not 1 <= self.max_friction <= 5:
                raise ValidationError("maximum friction must be between 1 and 5")

    def matches(self, run: Run) -> bool:
        if self.project is not None and run.project != self.project:
            return False
        if self.model is not None and run.model != self.model:
            return False
        if self.task_type is not None and run.task_type != self.task_type:
            return False
        if self.status is not None and run.status is not self.status:
            return False
        if self.started_from is not None and run.started_at < self.started_from:
            return False
        if self.started_to is not None and run.started_at > self.started_to:
            return False
        if self.min_evaluation is not None and (
            run.evaluation_score is None or run.evaluation_score < self.min_evaluation
        ):
            return False
        return not (
            self.max_friction is not None
            and (run.friction_score is None or run.friction_score > self.max_friction)
        )
