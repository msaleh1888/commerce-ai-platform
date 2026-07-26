from __future__ import annotations

import base64
import hashlib
import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from commerce_ai_api.modules.catalog.application.contracts import CatalogLexicalDocumentReader
from commerce_ai_api.modules.catalog.application.dtos import LexicalDocumentMatchDTO, LexicalDocumentQuery
from commerce_ai_api.modules.retrieval.application.errors import InvalidSearchCursorError, InvalidSearchQueryError


_CONFIG_ID = "lexical_postgres_fts_v1"
_CONFIG_VERSION = "2026-07-26"


@dataclass(frozen=True)
class SearchProductsRequest:
    tenant_id: str
    query: str
    cursor: str | None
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
    brand: str | None
    category: str | None
    price: Decimal
    currency: str
    score: float
    matched_fields: tuple[str, ...]
    import_id: str
    source_row_number: int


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


class SearchProducts:
    def __init__(
        self,
        catalog_reader: CatalogLexicalDocumentReader,
        *,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._catalog_reader = catalog_reader
        self._clock = clock or (lambda: datetime.now(UTC))

    def execute(self, request: SearchProductsRequest) -> SearchProductsResult:
        normalized_query = _normalize_query(request.query)
        query_hash = _query_hash(normalized_query)
        decoded_cursor = _decode_cursor(request.cursor) if request.cursor else None
        if decoded_cursor is not None:
            if decoded_cursor.query_hash != query_hash or decoded_cursor.config_id != _CONFIG_ID:
                raise InvalidSearchCursorError("Search cursor does not match this query.")
            as_of = decoded_cursor.as_of
            cursor_rank = decoded_cursor.rank
            cursor_product_id = decoded_cursor.product_id
        else:
            as_of = self._clock()
            cursor_rank = None
            cursor_product_id = None

        page = self._catalog_reader.search(
            LexicalDocumentQuery(
                tenant_id=request.tenant_id,
                normalized_query=normalized_query,
                as_of=as_of,
                cursor_rank=cursor_rank,
                cursor_product_id=cursor_product_id,
                limit=request.limit,
            )
        )
        items = tuple(_to_result_item(match, position=index + 1) for index, match in enumerate(page.items))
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


def _query_hash(normalized_query: str) -> str:
    return hashlib.sha256(f"{_CONFIG_ID}:{normalized_query}".encode("utf-8")).hexdigest()


def _to_result_item(match: LexicalDocumentMatchDTO, *, position: int) -> SearchResultItemDTO:
    return SearchResultItemDTO(
        product_id=match.product_id,
        position=position,
        title=match.title,
        supplier_sku=match.supplier_sku,
        brand=match.brand,
        category=match.category,
        price=match.price,
        currency=match.currency,
        score=match.score,
        matched_fields=match.matched_fields,
        import_id=match.import_id,
        source_row_number=match.source_row_number,
    )


def _encode_cursor(cursor: _DecodedCursor) -> str:
    payload = {
        "v": 1,
        "queryHash": cursor.query_hash,
        "configId": cursor.config_id,
        "asOf": cursor.as_of.astimezone(UTC).isoformat(),
        "rank": cursor.rank,
        "productId": cursor.product_id,
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _decode_cursor(cursor: str) -> _DecodedCursor:
    try:
        padded = cursor + ("=" * (-len(cursor) % 4))
        payload: Any = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")))
        if (
            not isinstance(payload, dict)
            or payload.get("v") != 1
            or not isinstance(payload.get("queryHash"), str)
            or not isinstance(payload.get("configId"), str)
            or not isinstance(payload.get("asOf"), str)
            or not isinstance(payload.get("rank"), (int, float))
            or not isinstance(payload.get("productId"), str)
        ):
            raise ValueError
        return _DecodedCursor(
            query_hash=payload["queryHash"],
            config_id=payload["configId"],
            as_of=datetime.fromisoformat(payload["asOf"]),
            rank=float(payload["rank"]),
            product_id=payload["productId"],
        )
    except Exception as exc:
        raise InvalidSearchCursorError("Search cursor is invalid.") from exc
