from __future__ import annotations

import base64
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from commerce_ai_api.modules.catalog.application.errors import InvalidProductCursorError


_CURSOR_VERSION = 1


@dataclass(frozen=True)
class ProductBrowserCursor:
    as_of: datetime
    last_updated_at: datetime
    last_id: str
    lifecycle_statuses: tuple[str, ...]


def encode_product_browser_cursor(cursor: ProductBrowserCursor) -> str:
    payload = {
        "version": _CURSOR_VERSION,
        "asOf": _utc_isoformat(cursor.as_of),
        "lastUpdatedAt": _utc_isoformat(cursor.last_updated_at),
        "lastId": cursor.last_id,
        "lifecycleStatuses": list(cursor.lifecycle_statuses),
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def decode_product_browser_cursor(value: str) -> ProductBrowserCursor:
    try:
        padded = value + ("=" * (-len(value) % 4))
        payload: Any = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")))
        if set(payload) != {"version", "asOf", "lastUpdatedAt", "lastId", "lifecycleStatuses"}:
            raise ValueError
        if payload["version"] != _CURSOR_VERSION or not isinstance(payload["lastId"], str) or not payload["lastId"]:
            raise ValueError
        if not isinstance(payload["lifecycleStatuses"], list) or not all(
            isinstance(item, str) for item in payload["lifecycleStatuses"]
        ):
            raise ValueError
        as_of = _parse_utc(payload["asOf"])
        last_updated_at = _parse_utc(payload["lastUpdatedAt"])
        if last_updated_at > as_of:
            raise ValueError
        return ProductBrowserCursor(
            as_of=as_of,
            last_updated_at=last_updated_at,
            last_id=payload["lastId"],
            lifecycle_statuses=tuple(payload["lifecycleStatuses"]),
        )
    except Exception as exc:
        raise InvalidProductCursorError("Product cursor is invalid.") from exc


def _parse_utc(value: Any) -> datetime:
    if not isinstance(value, str):
        raise ValueError
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError
    return parsed.astimezone(UTC)


def _utc_isoformat(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")
