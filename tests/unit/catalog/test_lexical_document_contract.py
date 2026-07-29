from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

from commerce_ai_api.modules.catalog.application.contracts import CatalogLexicalDocumentReader
from commerce_ai_api.modules.catalog.application.dtos import LexicalDocumentMatchDTO, LexicalDocumentQuery


def test_lexical_document_query_requires_tenant_scope() -> None:
    query = LexicalDocumentQuery(
        tenant_id="tenant_northstar",
        normalized_query="trail shoe",
        as_of=datetime(2026, 7, 26, tzinfo=UTC),
        cursor_rank=None,
        cursor_product_id=None,
        limit=20,
    )

    assert query.tenant_id == "tenant_northstar"
    assert query.normalized_query == "trail shoe"


def test_lexical_document_match_is_plain_data_without_persistence_payload() -> None:
    match = LexicalDocumentMatchDTO(
        product_id="supplier_product_1",
        title="Trail Shoe",
        supplier_sku="SKU-1",
        catalog_source_id="catalog_source_main",
        lifecycle_status="active",
        brand="Northstar",
        category="Footwear",
        price=Decimal("89.99"),
        currency="USD",
        import_id="import_1",
        source_row_number=3,
        score=0.42,
        matched_fields=("title", "supplierSku"),
    )

    assert match.product_id == "supplier_product_1"
    assert match.matched_fields == ("title", "supplierSku")
    assert not hasattr(match, "raw_source")
    assert not hasattr(match, "tenant_id")


def test_catalog_lexical_reader_is_public_search_protocol() -> None:
    assert hasattr(CatalogLexicalDocumentReader, "search")
