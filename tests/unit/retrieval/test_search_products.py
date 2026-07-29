from __future__ import annotations

import base64
import json
from datetime import UTC, datetime
from decimal import Decimal
from math import inf, nan

import pytest

from commerce_ai_api.modules.catalog.application.dtos import LexicalDocumentMatchDTO, LexicalDocumentPageDTO
from commerce_ai_api.modules.retrieval.application.errors import InvalidSearchCursorError, InvalidSearchQueryError
from commerce_ai_api.modules.retrieval.application.use_cases import (
    SearchProducts,
    SearchProductsRequest,
    SuggestSearchFilterOptions,
    SuggestSearchFilterOptionsRequest,
)


class RecordingCatalogReader:
    def __init__(self, page: LexicalDocumentPageDTO) -> None:
        self.page = page
        self.queries = []

    def search(self, query):
        self.queries.append(query)
        return self.page


class RecordingFilterOptionReader:
    def __init__(self) -> None:
        self.requests = []

    def suggest_options(self, *, tenant_id, field, q, limit):
        self.requests.append({"tenant_id": tenant_id, "field": field, "q": q, "limit": limit})
        return ()


def _match(product_id: str, score: float = 0.5) -> LexicalDocumentMatchDTO:
    return LexicalDocumentMatchDTO(
        product_id=product_id,
        title="Trail Shoe",
        supplier_sku="SKU-1",
        catalog_source_id="catalog_source_main",
        lifecycle_status="active",
        brand="Northstar",
        category="Footwear",
        price=Decimal("89.99"),
        currency="USD",
        import_id="import_1",
        source_row_number=7,
        score=score,
        matched_fields=("title", "supplierSku"),
    )


def _cursor_payload(**overrides):
    payload = {
        "v": 1,
        "queryHash": "will-be-overridden",
        "configId": "lexical_postgres_fts_v1",
        "asOf": "2026-07-26T00:00:00+00:00",
        "rank": 0.5,
        "productId": "supplier_product_1",
        "position": 1,
    }
    payload.update(overrides)
    return payload


def _encode_payload(payload) -> str:
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def test_lexical_postgres_fts_v1_search_preserves_evidence_and_not_confidence() -> None:
    reader = RecordingCatalogReader(LexicalDocumentPageDTO(items=(_match("supplier_product_1"),), has_next_page=True))
    use_case = SearchProducts(reader, clock=lambda: datetime(2026, 7, 26, tzinfo=UTC))

    result = use_case.execute(SearchProductsRequest(tenant_id="tenant_northstar", query="  trail   shoe  ", cursor=None, limit=20))

    assert result.mode == "lexical"
    assert result.configuration.id == "lexical_postgres_fts_v1"
    assert result.configuration.version == "2026-07-26"
    assert result.query.submitted == "  trail   shoe  "
    assert result.query.normalized == "trail shoe"
    assert reader.queries[0].tenant_id == "tenant_northstar"
    assert reader.queries[0].normalized_query == "trail shoe"
    assert result.items[0].position == 1
    assert result.items[0].score == 0.5
    assert result.items[0].matched_fields == ("title", "supplierSku")
    assert not hasattr(result.items[0], "confidence")
    assert result.next_cursor is not None


def test_blank_query_is_rejected_before_catalog_reader_call() -> None:
    reader = RecordingCatalogReader(LexicalDocumentPageDTO(items=(), has_next_page=False))
    use_case = SearchProducts(reader, clock=lambda: datetime(2026, 7, 26, tzinfo=UTC))

    with pytest.raises(InvalidSearchQueryError):
        use_case.execute(SearchProductsRequest(tenant_id="tenant_northstar", query="   ", cursor=None, limit=20))

    assert reader.queries == []


def test_malformed_and_mismatched_cursors_are_rejected() -> None:
    reader = RecordingCatalogReader(LexicalDocumentPageDTO(items=(_match("supplier_product_1"),), has_next_page=True))
    use_case = SearchProducts(reader, clock=lambda: datetime(2026, 7, 26, tzinfo=UTC))
    first = use_case.execute(SearchProductsRequest(tenant_id="tenant_northstar", query="trail", cursor=None, limit=20))

    with pytest.raises(InvalidSearchCursorError):
        use_case.execute(SearchProductsRequest(tenant_id="tenant_northstar", query="trail", cursor="not-a-cursor", limit=20))
    with pytest.raises(InvalidSearchCursorError):
        use_case.execute(SearchProductsRequest(tenant_id="tenant_northstar", query="boot", cursor=first.next_cursor, limit=20))


@pytest.mark.parametrize(
    ("name", "cursor_factory"),
    [
        ("invalid base64url", lambda valid: "not+a+base64url"),
        ("invalid json", lambda valid: base64.urlsafe_b64encode(b"{").decode("ascii").rstrip("=")),
        ("duplicate keys", lambda valid: base64.urlsafe_b64encode(
            b'{"v":1,"v":1,"queryHash":"x","configId":"lexical_postgres_fts_v1","asOf":"2026-07-26T00:00:00+00:00","rank":0.5,"productId":"supplier_product_1","position":1}'
        ).decode("ascii").rstrip("=")),
        ("missing key", lambda valid: _encode_payload({key: value for key, value in valid.items() if key != "position"})),
        ("extra key", lambda valid: _encode_payload({**valid, "offset": 20})),
        ("non v1", lambda valid: _encode_payload({**valid, "v": 2})),
        ("naive date", lambda valid: _encode_payload({**valid, "asOf": "2026-07-26T00:00:00"})),
        ("non utc date", lambda valid: _encode_payload({**valid, "asOf": "2026-07-26T03:00:00+03:00"})),
        ("empty product id", lambda valid: _encode_payload({**valid, "productId": ""})),
        ("boolean rank", lambda valid: _encode_payload({**valid, "rank": True})),
        ("non finite rank", lambda valid: _encode_payload({**valid, "rank": inf})),
        ("nan rank", lambda valid: _encode_payload({**valid, "rank": nan})),
        ("negative rank", lambda valid: _encode_payload({**valid, "rank": -0.1})),
        ("invalid position", lambda valid: _encode_payload({**valid, "position": 0})),
    ],
)
def test_invalid_cursor_contract_inputs_are_rejected_before_catalog_reader_call(name, cursor_factory) -> None:
    reader = RecordingCatalogReader(LexicalDocumentPageDTO(items=(_match("supplier_product_1"),), has_next_page=True))
    use_case = SearchProducts(reader, clock=lambda: datetime(2026, 7, 26, tzinfo=UTC))
    first = use_case.execute(SearchProductsRequest(tenant_id="tenant_northstar", query="trail", cursor=None, limit=20))

    raw_first = base64.urlsafe_b64decode(first.next_cursor + ("=" * (-len(first.next_cursor) % 4)))
    valid = json.loads(raw_first)
    reader.queries.clear()

    with pytest.raises(InvalidSearchCursorError):
        use_case.execute(
            SearchProductsRequest(
                tenant_id="tenant_northstar",
                query="trail",
                cursor=cursor_factory(valid),
                limit=20,
            )
        )

    assert reader.queries == [], name


def test_page_two_positions_continue_from_cursor_position() -> None:
    first_reader = RecordingCatalogReader(LexicalDocumentPageDTO(items=(_match("supplier_product_1"),), has_next_page=True))
    use_case = SearchProducts(first_reader, clock=lambda: datetime(2026, 7, 26, tzinfo=UTC))
    first = use_case.execute(SearchProductsRequest(tenant_id="tenant_northstar", query="trail", cursor=None, limit=1))

    second_reader = RecordingCatalogReader(
        LexicalDocumentPageDTO(items=(_match("supplier_product_2", score=0.4), _match("supplier_product_3", score=0.3)), has_next_page=False)
    )
    use_case = SearchProducts(second_reader, clock=lambda: datetime(2026, 7, 27, tzinfo=UTC))
    second = use_case.execute(
        SearchProductsRequest(tenant_id="tenant_northstar", query="trail", cursor=first.next_cursor, limit=2)
    )

    assert [item.position for item in second.items] == [2, 3]


def test_filters_are_canonicalized_once_before_catalog_reader_call() -> None:
    reader = RecordingCatalogReader(LexicalDocumentPageDTO(items=(_match("supplier_product_1"),), has_next_page=False))
    use_case = SearchProducts(reader, clock=lambda: datetime(2026, 7, 26, tzinfo=UTC))

    use_case.execute(
        SearchProductsRequest(
            tenant_id="tenant_northstar",
            query="trail",
            cursor=None,
            limit=20,
            brand=(" Northstar  Retail ", "northstar retail"),
            category=(" Foot   Wear ",),
            currency="USD",
            min_price="80.00",
            max_price="100",
        )
    )

    assert reader.queries[0].filters.brand_keys == ("northstar retail",)
    assert reader.queries[0].filters.category_keys == ("foot wear",)
    assert reader.queries[0].filters.currency == "USD"
    assert reader.queries[0].filters.min_price == Decimal("80.00")
    assert reader.queries[0].filters.max_price == Decimal("100")


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"brand": ("",)}, "blank brand"),
        ({"category": ("x" * 65,)}, "oversized category"),
        ({"brand": tuple(f"brand-{index}" for index in range(21))}, "too many brands"),
        ({"category": tuple(f"category-{index}" for index in range(21))}, "too many categories"),
        ({"currency": "usd"}, "malformed currency"),
        ({"currency": "US1"}, "malformed currency"),
        ({"currency": "USD", "min_price": "-0.01"}, "negative price"),
        ({"currency": "USD", "max_price": "1.234"}, "three decimal price"),
        ({"min_price": "1.00"}, "price without currency"),
        ({"currency": "USD", "min_price": "100.00", "max_price": "99.99"}, "max below min"),
        ({"currency": "USD", "min_price": "NaN"}, "nan price"),
        ({"currency": "USD", "min_price": "sNaN"}, "snan price"),
        ({"currency": "USD", "min_price": "Infinity"}, "infinite price"),
        ({"currency": "USD", "min_price": "-Infinity"}, "negative infinite price"),
    ],
)
def test_invalid_filters_are_rejected_before_catalog_reader_call(overrides, message) -> None:
    reader = RecordingCatalogReader(LexicalDocumentPageDTO(items=(), has_next_page=False))
    use_case = SearchProducts(reader, clock=lambda: datetime(2026, 7, 26, tzinfo=UTC))

    with pytest.raises(InvalidSearchQueryError):
        use_case.execute(
            SearchProductsRequest(
                tenant_id="tenant_northstar",
                query="trail",
                cursor=None,
                limit=20,
                **overrides,
            )
        )

    assert reader.queries == [], message


def test_filter_order_and_duplicates_bind_to_same_cursor_hash() -> None:
    page = LexicalDocumentPageDTO(items=(_match("supplier_product_1"),), has_next_page=True)
    first = SearchProducts(RecordingCatalogReader(page), clock=lambda: datetime(2026, 7, 26, tzinfo=UTC)).execute(
        SearchProductsRequest(
            tenant_id="tenant_northstar",
            query="trail",
            cursor=None,
            limit=20,
            brand=("Northstar", "Alpine", "northstar"),
            category=("Footwear",),
            currency="USD",
            min_price="80.00",
            max_price="100.00",
        )
    )
    second = SearchProducts(RecordingCatalogReader(page), clock=lambda: datetime(2026, 7, 26, tzinfo=UTC)).execute(
        SearchProductsRequest(
            tenant_id="tenant_northstar",
            query="trail",
            cursor=None,
            limit=20,
            brand=(" alpine ", "NORTHSTAR"),
            category=(" footwear ",),
            currency="USD",
            min_price="80.0",
            max_price="100",
        )
    )

    assert first.next_cursor == second.next_cursor


def test_cursor_cannot_be_reused_when_filters_change() -> None:
    page = LexicalDocumentPageDTO(items=(_match("supplier_product_1"),), has_next_page=True)
    first = SearchProducts(RecordingCatalogReader(page), clock=lambda: datetime(2026, 7, 26, tzinfo=UTC)).execute(
        SearchProductsRequest(
            tenant_id="tenant_northstar",
            query="trail",
            cursor=None,
            limit=20,
            brand=("Northstar",),
        )
    )
    reader = RecordingCatalogReader(page)

    with pytest.raises(InvalidSearchCursorError):
        SearchProducts(reader, clock=lambda: datetime(2026, 7, 27, tzinfo=UTC)).execute(
            SearchProductsRequest(
                tenant_id="tenant_northstar",
                query="trail",
                cursor=first.next_cursor,
                limit=20,
                brand=("Alpine",),
            )
        )

    assert reader.queries == []


def test_filter_option_suggestions_are_validated_and_tenant_scoped() -> None:
    reader = RecordingFilterOptionReader()
    use_case = SuggestSearchFilterOptions(reader)

    use_case.execute(
        SuggestSearchFilterOptionsRequest(
            tenant_id="tenant_northstar",
            field="brand",
            q="  Nor  ",
            limit=20,
        )
    )

    use_case.execute(
        SuggestSearchFilterOptionsRequest(
            tenant_id="tenant_northstar",
            field="currency",
            q=" usd ",
            limit=20,
        )
    )

    assert reader.requests == [
        {"tenant_id": "tenant_northstar", "field": "brand", "q": "nor", "limit": 20},
        {"tenant_id": "tenant_northstar", "field": "currency", "q": "USD", "limit": 20},
    ]


@pytest.mark.parametrize(
    "option_request",
    [
        SuggestSearchFilterOptionsRequest(tenant_id="tenant_northstar", field="status", q=None, limit=20),
        SuggestSearchFilterOptionsRequest(tenant_id="tenant_northstar", field="brand", q="x" * 65, limit=20),
        SuggestSearchFilterOptionsRequest(tenant_id="tenant_northstar", field="brand", q=None, limit=0),
        SuggestSearchFilterOptionsRequest(tenant_id="tenant_northstar", field="brand", q=None, limit=21),
    ],
)
def test_invalid_filter_option_request_is_rejected_before_catalog_reader_call(option_request) -> None:
    reader = RecordingFilterOptionReader()
    use_case = SuggestSearchFilterOptions(reader)

    with pytest.raises(InvalidSearchQueryError):
        use_case.execute(option_request)

    assert reader.requests == []
