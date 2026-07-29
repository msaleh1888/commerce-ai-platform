from __future__ import annotations

import base64
import binascii
import hashlib
import json
import math
import re
from collections.abc import Callable
from dataclasses import dataclass
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from commerce_ai_api.modules.catalog.application.contracts import CatalogLexicalDocumentReader, CatalogProductFilterOptionReader
from commerce_ai_api.modules.catalog.application.dtos import (
    LexicalDocumentMatchDTO,
    LexicalDocumentQuery,
    SearchFilterOptionDTO,
    SupplierProductFilterDTO,
)
from commerce_ai_api.modules.catalog_ingestion.application.contracts import CatalogSourceDisplayReader
from commerce_ai_api.modules.retrieval.application.errors import InvalidSearchCursorError, InvalidSearchQueryError


_CONFIG_ID = "lexical_postgres_fts_v1"
_CONFIG_VERSION = "2026-07-26"
_CURSOR_KEYS = frozenset({"v", "queryHash", "configId", "asOf", "rank", "productId", "position", "filters"})
_BASE64URL_PATTERN = re.compile(r"^[A-Za-z0-9_-]+$")
_CURRENCY_PATTERN = re.compile(r"^[A-Z]{3}$")
_WHITESPACE_PATTERN = re.compile(r"\s+")
_DEFAULT_LIFECYCLE_STATUSES = ("active", "unknown")
_VALID_LIFECYCLE_STATUSES = frozenset({"active", "inactive", "unknown"})


@dataclass(frozen=True)
class SearchProductsRequest:
    tenant_id: str
    query: str
    cursor: str | None
    limit: int
    brand: tuple[str, ...] = ()
    category: tuple[str, ...] = ()
    currency: str | None = None
    min_price: str | Decimal | None = None
    max_price: str | Decimal | None = None
    lifecycle_statuses: tuple[str, ...] = _DEFAULT_LIFECYCLE_STATUSES


@dataclass(frozen=True)
class SuggestSearchFilterOptionsRequest:
    tenant_id: str
    field: str
    q: str | None
    limit: int


@dataclass(frozen=True)
class SearchQueryDTO:
    submitted: str
    normalized: str


@dataclass(frozen=True)
class SearchConfigurationDTO:
    id: str
    version: str


@dataclass(frozen=True)
class SearchResultItemDTO:
    product_id: str
    position: int
    title: str
    supplier_sku: str
    catalog_source_id: str
    lifecycle_status: str
    brand: str | None
    category: str | None
    price: Decimal
    currency: str
    score: float
    matched_fields: tuple[str, ...]
    import_id: str
    source_row_number: int
    catalog_source_display_name: str | None = None


@dataclass(frozen=True)
class SearchProductsResult:
    query: SearchQueryDTO
    mode: str
    configuration: SearchConfigurationDTO
    items: tuple[SearchResultItemDTO, ...]
    next_cursor: str | None
    limit: int


@dataclass(frozen=True)
class _DecodedCursor:
    query_hash: str
    config_id: str
    as_of: datetime
    rank: float
    product_id: str
    position: int
    filters: dict[str, Any]


class SearchProducts:
    def __init__(
        self,
        catalog_reader: CatalogLexicalDocumentReader,
        source_display_reader: CatalogSourceDisplayReader | None = None,
        *,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._catalog_reader = catalog_reader
        self._source_display_reader = source_display_reader or _NoSourceDisplayReader()
        self._clock = clock or (lambda: datetime.now(UTC))

    def execute(self, request: SearchProductsRequest) -> SearchProductsResult:
        normalized_query = _normalize_query(request.query)
        filters = _canonicalize_filters(request)
        filter_spec = _filter_spec(filters)
        query_hash = _query_hash(normalized_query, filter_spec)
        decoded_cursor = _decode_cursor(request.cursor) if request.cursor else None
        if decoded_cursor is not None:
            if decoded_cursor.query_hash != query_hash or decoded_cursor.config_id != _CONFIG_ID or decoded_cursor.filters != filter_spec:
                raise InvalidSearchCursorError("Search cursor does not match this query.")
            as_of = decoded_cursor.as_of
            cursor_rank = decoded_cursor.rank
            cursor_product_id = decoded_cursor.product_id
            start_position = decoded_cursor.position + 1
        else:
            as_of = self._clock()
            cursor_rank = None
            cursor_product_id = None
            start_position = 1

        page = self._catalog_reader.search(
            LexicalDocumentQuery(
                tenant_id=request.tenant_id,
                normalized_query=normalized_query,
                as_of=as_of,
                cursor_rank=cursor_rank,
                cursor_product_id=cursor_product_id,
                limit=request.limit,
                filters=filters,
            )
        )
        items = tuple(_to_result_item(match, position=position) for position, match in enumerate(page.items, start=start_position))
        items = _enrich_search_items(
            tenant_id=request.tenant_id,
            items=items,
            source_display_reader=self._source_display_reader,
        )
        next_cursor = None
        if page.has_next_page and items:
            last_item = items[-1]
            next_cursor = _encode_cursor(
                _DecodedCursor(
                    query_hash=query_hash,
                    config_id=_CONFIG_ID,
                    as_of=as_of,
                    rank=last_item.score,
                    product_id=last_item.product_id,
                    position=last_item.position,
                    filters=filter_spec,
                )
            )
        return SearchProductsResult(
            query=SearchQueryDTO(submitted=request.query, normalized=normalized_query),
            mode="lexical",
            configuration=SearchConfigurationDTO(id=_CONFIG_ID, version=_CONFIG_VERSION),
            items=items,
            next_cursor=next_cursor,
            limit=request.limit,
        )


def _normalize_query(query: str) -> str:
    normalized = " ".join(query.strip().split())
    if not normalized or len(normalized) > 200:
        raise InvalidSearchQueryError("Search query must contain 1 through 200 characters.")
    return normalized


def _canonicalize_filters(request: SearchProductsRequest) -> SupplierProductFilterDTO:
    brand_keys = _canonicalize_keys(request.brand, field="brand")
    category_keys = _canonicalize_keys(request.category, field="category")
    currency = request.currency.strip() if request.currency is not None else None
    if currency is not None and not _CURRENCY_PATTERN.fullmatch(currency):
        raise InvalidSearchQueryError("Currency must be an ISO 4217 uppercase code.")
    min_price = _canonicalize_price(request.min_price)
    max_price = _canonicalize_price(request.max_price)
    if (min_price is not None or max_price is not None) and currency is None:
        raise InvalidSearchQueryError("Price filters require currency.")
    if min_price is not None and max_price is not None and max_price < min_price:
        raise InvalidSearchQueryError("Maximum price must be greater than or equal to minimum price.")
    return SupplierProductFilterDTO(
        brand_keys=brand_keys,
        category_keys=category_keys,
        currency=currency,
        min_price=min_price,
        max_price=max_price,
        lifecycle_statuses=_canonicalize_lifecycle_statuses(request.lifecycle_statuses),
    )


def _canonicalize_keys(values: tuple[str, ...], *, field: str) -> tuple[str, ...]:
    if len(values) > 20:
        raise InvalidSearchQueryError(f"Too many {field} filters.")
    keys: set[str] = set()
    for value in values:
        key = _WHITESPACE_PATTERN.sub(" ", value.strip()).lower()
        if not key or len(key) > 64:
            raise InvalidSearchQueryError(f"{field} filters must contain 1 through 64 characters.")
        keys.add(key)
    return tuple(sorted(keys))


def _canonicalize_price(value: str | Decimal | None) -> Decimal | None:
    if value is None:
        return None
    try:
        price = value if isinstance(value, Decimal) else Decimal(value.strip())
    except (AttributeError, InvalidOperation) as exc:
        raise InvalidSearchQueryError("Price filters must be decimals.") from exc
    if not price.is_finite():
        raise InvalidSearchQueryError("Price filters must be finite decimals.")
    if price < 0 or price.as_tuple().exponent < -2:
        raise InvalidSearchQueryError("Price filters must be non-negative decimals with scale at most two.")
    return price


def _canonicalize_lifecycle_statuses(values: tuple[str, ...]) -> tuple[str, ...]:
    if not values:
        values = _DEFAULT_LIFECYCLE_STATUSES
    statuses = tuple(sorted(set(value.strip().casefold() for value in values)))
    if any(status not in _VALID_LIFECYCLE_STATUSES for status in statuses):
        raise InvalidSearchQueryError("Lifecycle status filters are invalid.")
    return statuses


def _filter_spec(filters: SupplierProductFilterDTO) -> dict[str, Any]:
    return {
        "brand": list(filters.brand_keys),
        "category": list(filters.category_keys),
        "currency": filters.currency,
        "minPrice": _canonical_price_text(filters.min_price),
        "maxPrice": _canonical_price_text(filters.max_price),
        "lifecycleStatuses": list(filters.lifecycle_statuses),
    }


def _query_hash(normalized_query: str, filter_spec: dict[str, Any]) -> str:
    serialized_filters = json.dumps(filter_spec, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(f"{_CONFIG_ID}:{normalized_query}:{serialized_filters}".encode("utf-8")).hexdigest()


def _canonical_price_text(price: Decimal | None) -> str | None:
    if price is None:
        return None
    return format(price.normalize(), "f")


def _to_result_item(match: LexicalDocumentMatchDTO, *, position: int) -> SearchResultItemDTO:
    return SearchResultItemDTO(
        product_id=match.product_id,
        position=position,
        title=match.title,
        supplier_sku=match.supplier_sku,
        catalog_source_id=match.catalog_source_id,
        catalog_source_display_name=match.catalog_source_display_name,
        lifecycle_status=match.lifecycle_status,
        brand=match.brand,
        category=match.category,
        price=match.price,
        currency=match.currency,
        score=match.score,
        matched_fields=match.matched_fields,
        import_id=match.import_id,
        source_row_number=match.source_row_number,
    )


def _enrich_search_items(
    *,
    tenant_id: str,
    items: tuple[SearchResultItemDTO, ...],
    source_display_reader: CatalogSourceDisplayReader,
) -> tuple[SearchResultItemDTO, ...]:
    source_ids = tuple(sorted({item.catalog_source_id for item in items}))
    source_names = source_display_reader.get_display_names(tenant_id=tenant_id, source_ids=source_ids)
    return tuple(
        replace(
            item,
            catalog_source_display_name=(
                source_names[item.catalog_source_id].display_name if item.catalog_source_id in source_names else None
            ),
        )
        for item in items
    )


class _NoSourceDisplayReader:
    def get_display_names(self, *, tenant_id: str, source_ids: tuple[str, ...]):
        return {}


def _encode_cursor(cursor: _DecodedCursor) -> str:
    payload = {
        "v": 1,
        "queryHash": cursor.query_hash,
        "configId": cursor.config_id,
        "asOf": cursor.as_of.astimezone(UTC).isoformat(),
        "rank": cursor.rank,
        "productId": cursor.product_id,
        "position": cursor.position,
        "filters": cursor.filters,
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _decode_cursor(cursor: str) -> _DecodedCursor:
    try:
        if not cursor or not _BASE64URL_PATTERN.fullmatch(cursor):
            raise ValueError
        padded = cursor + ("=" * (-len(cursor) % 4))
        raw = base64.b64decode(padded.encode("ascii"), altchars=b"-_", validate=True)
        payload: Any = json.loads(raw, object_pairs_hook=_reject_duplicate_keys)
        if not isinstance(payload, dict) or set(payload) != _CURSOR_KEYS:
            raise ValueError
        if payload["v"] != 1:
            raise ValueError
        if not isinstance(payload["queryHash"], str) or not payload["queryHash"]:
            raise ValueError
        if not isinstance(payload["configId"], str) or not payload["configId"]:
            raise ValueError
        if not isinstance(payload["asOf"], str):
            raise ValueError
        as_of = datetime.fromisoformat(payload["asOf"])
        if as_of.tzinfo is None or as_of.utcoffset() != UTC.utcoffset(as_of) or as_of != as_of.astimezone(UTC):
            raise ValueError
        if isinstance(payload["rank"], bool) or not isinstance(payload["rank"], (int, float)):
            raise ValueError
        rank = float(payload["rank"])
        if not math.isfinite(rank) or rank < 0:
            raise ValueError
        if not isinstance(payload["productId"], str) or not payload["productId"]:
            raise ValueError
        if isinstance(payload["position"], bool) or not isinstance(payload["position"], int) or payload["position"] < 1:
            raise ValueError
        if not _is_valid_cursor_filter_spec(payload["filters"]):
            raise ValueError
        return _DecodedCursor(
            query_hash=payload["queryHash"],
            config_id=payload["configId"],
            as_of=as_of,
            rank=rank,
            product_id=payload["productId"],
            position=payload["position"],
            filters=payload["filters"],
        )
    except (binascii.Error, json.JSONDecodeError, UnicodeDecodeError, ValueError, TypeError) as exc:
        raise InvalidSearchCursorError("Search cursor is invalid.") from exc


class SuggestSearchFilterOptions:
    def __init__(self, option_reader: CatalogProductFilterOptionReader) -> None:
        self._option_reader = option_reader

    def execute(self, request: SuggestSearchFilterOptionsRequest) -> tuple[SearchFilterOptionDTO, ...]:
        if request.field not in {"brand", "category", "currency"}:
            raise InvalidSearchQueryError("Unsupported search filter field.")
        if request.limit < 1 or request.limit > 20:
            raise InvalidSearchQueryError("Search filter option limit must be 1 through 20.")
        q = _WHITESPACE_PATTERN.sub(" ", request.q.strip()) if request.q is not None else None
        if q:
            q = q.upper() if request.field == "currency" else q.lower()
        if q is not None and len(q) > 64:
            raise InvalidSearchQueryError("Search filter option prefix must be at most 64 characters.")
        return self._option_reader.suggest_options(
            tenant_id=request.tenant_id,
            field=request.field,
            q=q,
            limit=request.limit,
        )


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    payload: dict[str, Any] = {}
    for key, value in pairs:
        if key in payload:
            raise ValueError
        payload[key] = value
    return payload


def _is_valid_cursor_filter_spec(value: Any) -> bool:
    if not isinstance(value, dict) or set(value) != {
        "brand",
        "category",
        "currency",
        "minPrice",
        "maxPrice",
        "lifecycleStatuses",
    }:
        return False
    if not isinstance(value["brand"], list) or not all(isinstance(item, str) and item for item in value["brand"]):
        return False
    if not isinstance(value["category"], list) or not all(isinstance(item, str) and item for item in value["category"]):
        return False
    if value["currency"] is not None and not (isinstance(value["currency"], str) and _CURRENCY_PATTERN.fullmatch(value["currency"])):
        return False
    if value["minPrice"] is not None and not isinstance(value["minPrice"], str):
        return False
    if value["maxPrice"] is not None and not isinstance(value["maxPrice"], str):
        return False
    if not isinstance(value["lifecycleStatuses"], list) or not all(
        isinstance(item, str) and item in _VALID_LIFECYCLE_STATUSES for item in value["lifecycleStatuses"]
    ):
        return False
    return True
