"""Field validators shared by the domain models and filter object."""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from enum import Enum
from typing import Type, TypeVar

from agent_ledger.domain.errors import ValidationError

E = TypeVar("E", bound=Enum)


def required_text(value: object, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValidationError(f"{field_name} must be a non-empty string")
    return value.strip()


def optional_text(value: object, field_name: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValidationError(f"{field_name} must be a string")
    return value.strip() or None


def aware_utc(value: object, field_name: str) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise ValidationError(f"{field_name} must be a timezone-aware datetime")
    return value.astimezone(timezone.utc)


def optional_aware_utc(value: object, field_name: str) -> datetime | None:
    return None if value is None else aware_utc(value, field_name)


def optional_int(
    value: object, field_name: str, minimum: int, maximum: int | None = None
) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError(f"{field_name} must be an integer")
    if value < minimum or (maximum is not None and value > maximum):
        bounds = f"at least {minimum}" if maximum is None else f"between {minimum} and {maximum}"
        raise ValidationError(f"{field_name} must be {bounds}")
    return value


def required_score(value: object) -> int:
    score = optional_int(value, "score", minimum=0, maximum=100)
    if score is None:
        raise ValidationError("score is required")
    return score


def optional_cost(value: object) -> Decimal | None:
    if value is None:
        return None
    if not isinstance(value, Decimal):
        raise ValidationError("cost must be a Decimal")
    if not value.is_finite() or value < 0:
        raise ValidationError("cost must be a finite, non-negative amount")
    return value


def coerce_enum(enum_cls: Type[E], value: object, label: str) -> E:
    try:
        return enum_cls(value)
    except ValueError:
        raise ValidationError(f"invalid {label}: {value!r}") from None
