from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import pytest

from commerce_ai_api.modules.catalog.application.dtos import LexicalDocumentMatchDTO, LexicalDocumentPageDTO
from commerce_ai_api.modules.retrieval.application.errors import InvalidSearchCursorError, InvalidSearchQueryError
from commerce_ai_api.modules.retrieval.application.use_cases import SearchProducts, SearchProductsRequest


class RecordingCatalogReader:
    def __init__(self, page: LexicalDocumentPageDTO) -> None:
        self.page = page
        self.queries = []

    def search(self, query):
        self.queries.append(query)
        return self.page


def _match(product_id: str, score: float = 0.5) -> LexicalDocumentMatchDTO:
    return LexicalDocumentMatchDTO(
        product_id=product_id,
        title="Trail Shoe",
        supplier_sku="SKU-1",
        brand="Northstar",
        category="Footwear",
        price=Decimal("89.99"),
        currency="USD",
        import_id="import_1",
        source_row_number=7,
        score=score,
        matched_fields=("title", "supplierSku"),
    )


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
