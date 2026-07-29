from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from decimal import Decimal
import os
from uuid import uuid4

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from commerce_ai_api.db.base import Base
from commerce_ai_api.db.model_registry import load_persistence_models
from commerce_ai_api.modules.catalog.application.dtos import LexicalDocumentQuery, SupplierProductFilterDTO
from commerce_ai_api.modules.catalog.infrastructure.persistence.models import SupplierProductModel
from commerce_ai_api.modules.catalog.infrastructure.persistence.repositories import SupplierProductRepository
from commerce_ai_api.modules.catalog_ingestion.infrastructure.persistence.models import CatalogImportModel, CatalogSourceModel
from commerce_ai_api.modules.tenancy.infrastructure.persistence.models import TenantModel


_NOW = datetime(2026, 7, 26, 12, 0, tzinfo=UTC)


@contextmanager
def _postgres_session() -> Iterator[Session]:
    load_persistence_models()
    database_url = os.environ.get("COMMERCE_AI_TEST_DATABASE_URL")
    if database_url is None:
        raise RuntimeError("COMMERCE_AI_TEST_DATABASE_URL is required for PostgreSQL lexical FTS tests.")
    schema_name = f"lexical_test_{uuid4().hex}"
    engine = create_engine(database_url)
    connection = engine.connect()
    try:
        connection.execute(text(f'CREATE SCHEMA "{schema_name}"'))
        connection.execute(text(f'SET search_path TO "{schema_name}"'))
        Base.metadata.create_all(connection)
        session = Session(bind=connection, expire_on_commit=False)
        try:
            yield session
        finally:
            session.close()
    finally:
        connection.execute(text("ROLLBACK"))
        connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema_name}" CASCADE'))
        connection.commit()
        connection.close()
        engine.dispose()


def _seed_tenant(session: Session, tenant_id: str) -> None:
    source_id = f"catalog_source_legacy_{tenant_id}"
    session.add(TenantModel(id=tenant_id, name=tenant_id, slug=tenant_id, created_at=_NOW))
    session.flush()
    session.add(
        CatalogSourceModel(
            id=source_id,
            tenant_id=tenant_id,
            normalized_display_name="browser upload",
            display_name="Browser Upload",
            active=True,
            created_by_actor_id="system_test",
            create_operation_id=f"operation_source_{tenant_id}",
            created_at=_NOW,
        )
    )
    session.flush()
    session.add(
        CatalogImportModel(
            id=f"import_{tenant_id}",
            tenant_id=tenant_id,
            source_id=source_id,
            original_filename=f"{tenant_id}.csv",
            content_type="text/csv",
            artifact_key=f"imports/{tenant_id}/catalog.csv",
            sha256=("a" if tenant_id.endswith("northstar") else "b") * 64,
            byte_size=10,
            accepted_count=0,
            rejected_count=0,
            status="completed",
            operation_id=f"operation_{tenant_id}",
            correlation_id=f"correlation_{tenant_id}",
            created_at=_NOW,
            updated_at=_NOW,
        )
    )


def _product(
    product_id: str,
    *,
    tenant_id: str,
    row: int,
    title: str,
    sku: str,
    brand: str | None = None,
    category: str | None = None,
    gtin: str | None = None,
    mpn: str | None = None,
    price: Decimal = Decimal("89.99"),
    currency: str = "USD",
    updated_at: datetime = _NOW,
) -> SupplierProductModel:
    source_id = f"catalog_source_legacy_{tenant_id}"
    return SupplierProductModel(
        id=product_id,
        tenant_id=tenant_id,
        catalog_source_id=source_id,
        normalized_supplier_sku=" ".join(sku.strip().split()).casefold(),
        lifecycle_status="unknown",
        import_id=f"import_{tenant_id}",
        source_row_number=row,
        supplier_sku=sku,
        title=title,
        brand=brand,
        category=category,
        price=price,
        currency=currency,
        gtin=gtin,
        manufacturer_part_number=mpn,
        raw_source={"supplier_sku": sku},
        provenance={"sourceRowNumber": row},
        created_at=_NOW,
        updated_at=updated_at,
    )


def test_lexical_reader_filters_tenant_ranks_fields_pages_and_honors_snapshot() -> None:
    with _postgres_session() as session:
        _seed_tenant(session, "tenant_northstar")
        _seed_tenant(session, "tenant_acme")
        session.commit()
        session.add_all(
            [
                _product(
                    "supplier_product_a",
                    tenant_id="tenant_northstar",
                    row=1,
                    title="Trail Shoe",
                    sku="SKU-TRAIL-1",
                    brand="Northstar",
                    category=None,
                    gtin="0001112223334",
                    mpn="MPN-TRAIL-1",
                ),
                _product(
                    "supplier_product_b",
                    tenant_id="tenant_northstar",
                    row=2,
                    title="Trail Boot",
                    sku="SKU-TRAIL-2",
                    brand=None,
                    category="Footwear",
                ),
                _product(
                    "supplier_product_c",
                    tenant_id="tenant_northstar",
                    row=3,
                    title="Trail Sock",
                    sku="SOCK-1",
                    brand="Northstar",
                    category="Accessories",
                    updated_at=_NOW + timedelta(minutes=1),
                ),
                _product(
                    "supplier_product_z",
                    tenant_id="tenant_acme",
                    row=1,
                    title="Trail Shoe",
                    sku="ACME-TRAIL-1",
                    brand="Acme",
                    category="Footwear",
                    gtin="9998887776665",
                    mpn="MPN-ACME-1",
                ),
            ]
        )
        session.commit()

        repository = SupplierProductRepository(session)
        first_page = repository.search(
            LexicalDocumentQuery(
                tenant_id="tenant_northstar",
                normalized_query="trail",
                as_of=_NOW,
                cursor_rank=None,
                cursor_product_id=None,
                limit=1,
            )
        )

        assert [item.product_id for item in first_page.items] == ["supplier_product_a"]
        assert first_page.has_next_page
        assert "title" in first_page.items[0].matched_fields
        assert "supplierSku" in first_page.items[0].matched_fields

        second_page = repository.search(
            LexicalDocumentQuery(
                tenant_id="tenant_northstar",
                normalized_query="trail",
                as_of=_NOW,
                cursor_rank=first_page.items[-1].score,
                cursor_product_id=first_page.items[-1].product_id,
                limit=10,
            )
        )
        assert [item.product_id for item in second_page.items] == ["supplier_product_b"]
        assert not second_page.has_next_page
        assert all(item.product_id != "supplier_product_z" for item in second_page.items)

        identifier = repository.search(
            LexicalDocumentQuery(
                tenant_id="tenant_northstar",
                normalized_query="0001112223334",
                as_of=_NOW,
                cursor_rank=None,
                cursor_product_id=None,
                limit=20,
            )
        )
        assert [item.product_id for item in identifier.items] == ["supplier_product_a"]
        assert identifier.items[0].matched_fields == ("gtin",)

        foreign_only = repository.search(
            LexicalDocumentQuery(
                tenant_id="tenant_northstar",
                normalized_query="ACME-TRAIL-1",
                as_of=_NOW,
                cursor_rank=None,
                cursor_product_id=None,
                limit=20,
            )
        )
        assert foreign_only.items == ()


def test_lexical_reader_applies_filters_in_sql_with_tenant_currency_and_price_boundaries() -> None:
    with _postgres_session() as session:
        _seed_tenant(session, "tenant_northstar")
        _seed_tenant(session, "tenant_acme")
        session.commit()
        session.add_all(
            [
                _product(
                    "supplier_product_target",
                    tenant_id="tenant_northstar",
                    row=1,
                    title="Trail Shoe",
                    sku="NS-TRAIL-USD-8999",
                    brand=" Northstar   Retail ",
                    category="Foot   Wear",
                    price=Decimal("89.99"),
                    currency="USD",
                ),
                _product(
                    "supplier_product_low_boundary",
                    tenant_id="tenant_northstar",
                    row=2,
                    title="Trail Shoe",
                    sku="NS-TRAIL-USD-8000",
                    brand="Northstar Retail",
                    category="Foot Wear",
                    price=Decimal("80.00"),
                    currency="USD",
                ),
                _product(
                    "supplier_product_high_boundary",
                    tenant_id="tenant_northstar",
                    row=3,
                    title="Trail Shoe",
                    sku="NS-TRAIL-USD-10000",
                    brand="Northstar Retail",
                    category="Foot Wear",
                    price=Decimal("100.00"),
                    currency="USD",
                ),
                _product(
                    "supplier_product_wrong_currency",
                    tenant_id="tenant_northstar",
                    row=4,
                    title="Trail Shoe",
                    sku="NS-TRAIL-EUR-8999",
                    brand="Northstar Retail",
                    category="Foot Wear",
                    price=Decimal("89.99"),
                    currency="EUR",
                ),
                _product(
                    "supplier_product_foreign",
                    tenant_id="tenant_acme",
                    row=1,
                    title="Trail Shoe",
                    sku="ACME-TRAIL-USD-8999",
                    brand="Northstar Retail",
                    category="Foot Wear",
                    price=Decimal("89.99"),
                    currency="USD",
                ),
            ]
        )
        session.commit()

        repository = SupplierProductRepository(session)
        page = repository.search(
            LexicalDocumentQuery(
                tenant_id="tenant_northstar",
                normalized_query="trail",
                as_of=_NOW,
                cursor_rank=None,
                cursor_product_id=None,
                limit=20,
                filters=SupplierProductFilterDTO(
                    brand_keys=("northstar retail",),
                    category_keys=("foot wear",),
                    currency="USD",
                    min_price=Decimal("80.00"),
                    max_price=Decimal("100.00"),
                ),
            )
        )

        assert [item.product_id for item in page.items] == [
            "supplier_product_high_boundary",
            "supplier_product_low_boundary",
            "supplier_product_target",
        ]
        assert all(item.currency == "USD" for item in page.items)
        assert all(item.product_id != "supplier_product_foreign" for item in page.items)

        no_cross_currency = repository.search(
            LexicalDocumentQuery(
                tenant_id="tenant_northstar",
                normalized_query="trail",
                as_of=_NOW,
                cursor_rank=None,
                cursor_product_id=None,
                limit=20,
                filters=SupplierProductFilterDTO(currency="EUR", min_price=Decimal("80.00"), max_price=Decimal("100.00")),
            )
        )
        assert [item.product_id for item in no_cross_currency.items] == ["supplier_product_wrong_currency"]


def test_filter_option_suggestions_are_grouped_canonical_and_tenant_scoped() -> None:
    with _postgres_session() as session:
        _seed_tenant(session, "tenant_northstar")
        _seed_tenant(session, "tenant_acme")
        session.commit()
        session.add_all(
            [
                _product(
                    "supplier_product_brand_a",
                    tenant_id="tenant_northstar",
                    row=1,
                    title="Trail Shoe",
                    sku="NS-TRAIL-1",
                    brand=" Northstar   Retail ",
                    category="Footwear",
                    currency="USD",
                ),
                _product(
                    "supplier_product_brand_b",
                    tenant_id="tenant_northstar",
                    row=2,
                    title="Trail Pack",
                    sku="NS-TRAIL-2",
                    brand="northstar retail",
                    category="Packs",
                    currency="usd",
                ),
                _product(
                    "supplier_product_blank",
                    tenant_id="tenant_northstar",
                    row=3,
                    title="Trail Sock",
                    sku="NS-TRAIL-3",
                    brand="   ",
                    category="   ",
                    currency="   ",
                ),
                _product(
                    "supplier_product_foreign",
                    tenant_id="tenant_acme",
                    row=1,
                    title="Trail Shoe",
                    sku="ACME-TRAIL-1",
                    brand="Northstar Retail",
                    category="Footwear",
                    currency="USD",
                ),
            ]
        )
        session.commit()

        repository = SupplierProductRepository(session)

        assert repository.suggest_options(tenant_id="tenant_northstar", field="currency", q="USD", limit=20) == (
            repository.suggest_options(tenant_id="tenant_northstar", field="currency", q="usd", limit=20)[0],
        )
        assert repository.suggest_options(tenant_id="tenant_northstar", field="currency", q="Us", limit=20) == (
            repository.suggest_options(tenant_id="tenant_northstar", field="currency", q="USD", limit=20)[0],
        )
        brand_options = repository.suggest_options(tenant_id="tenant_northstar", field="brand", q=" northstar ", limit=20)
        category_options = repository.suggest_options(tenant_id="tenant_northstar", field="category", q=None, limit=20)
        foreign_options = repository.suggest_options(tenant_id="tenant_acme", field="brand", q="northstar", limit=20)

        assert [(option.display_value, option.normalized_key) for option in brand_options] == [
            ("Northstar Retail", "northstar retail")
        ]
        assert [(option.display_value, option.normalized_key) for option in category_options] == [
            ("Footwear", "footwear"),
            ("Packs", "packs"),
        ]
        assert [(option.display_value, option.normalized_key) for option in foreign_options] == [
            ("Northstar Retail", "northstar retail")
        ]
