from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal


def serialize_decimal(value: Decimal) -> str:
    return str(value)


def serialize_datetime(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")
