from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from commerce_ai_api.db.base import Base
from commerce_ai_api.db.model_registry import load_persistence_models
from commerce_ai_api.modules.catalog.infrastructure.persistence.models import SupplierProductModel
from commerce_ai_api.modules.catalog.infrastructure.persistence.repositories import SupplierProductRepository
from commerce_ai_api.modules.catalog_ingestion.infrastructure.persistence import models as ingestion_models
from commerce_ai_api.modules.catalog_ingestion.infrastructure.persistence.models import CatalogImportModel
from commerce_ai_api.modules.tenancy.infrastructure.persistence import models as tenancy_models
from commerce_ai_api.modules.tenancy.infrastructure.persistence.models import TenantModel


_ = (ingestion_models, tenancy_models)
_NOW = datetime(2026, 7, 26, 12, 0, tzinfo=UTC)


def _session() -> Session:
    load_persistence_models()
    engine = create_engine(
        "sqlite+pysqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    return Session(bind=engine, expire_on_commit=False)


def _seed_import(session: Session, tenant_id: str) -> None:
    session.add(TenantModel(id=tenant_id, name=tenant_id, slug=tenant_id, created_at=_NOW))
    session.add(
        CatalogImportModel(
            id=f"import_{tenant_id}",
            tenant_id=tenant_id,
            source_id="browser_upload",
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


def _product(product_id: str, *, tenant_id: str, row: int, updated_at: datetime) -> SupplierProductModel:
    return SupplierProductModel(
        id=product_id,
        tenant_id=tenant_id,
        import_id=f"import_{tenant_id}",
        source_row_number=row,
        supplier_sku=f"SKU-{row}",
        title=f"Product {row}",
        brand=None,
        category="Footwear",
        price=Decimal("10.00"),
        currency="USD",
        gtin=None,
        manufacturer_part_number=None,
        raw_source={"supplier_sku": f"SKU-{row}"},
        provenance={"mappingVersion": "m3_supplier_v1", "sourceRowNumber": row, "importId": f"import_{tenant_id}"},
        created_at=updated_at,
        updated_at=updated_at,
    )


def test_browser_repository_keysets_by_tenant_snapshot_and_product_detail_is_isolated() -> None:
    session = _session()
    _seed_import(session, "tenant_northstar")
    _seed_import(session, "tenant_acme")
    session.add_all(
        [
            _product("supplier_product_a", tenant_id="tenant_northstar", row=1, updated_at=_NOW),
            _product("supplier_product_b", tenant_id="tenant_northstar", row=2, updated_at=_NOW - timedelta(minutes=1)),
            _product("supplier_product_newer", tenant_id="tenant_northstar", row=3, updated_at=_NOW + timedelta(minutes=1)),
            _product("supplier_product_foreign", tenant_id="tenant_acme", row=1, updated_at=_NOW),
        ]
    )
    session.commit()
    repository = SupplierProductRepository(session)

    first_page = repository.browse(
        tenant_id="tenant_northstar",
        as_of=_NOW,
        last_updated_at=None,
        last_id=None,
        limit=1,
    )
    second_page = repository.browse(
        tenant_id="tenant_northstar",
        as_of=_NOW,
        last_updated_at=first_page.items[-1].updated_at,
        last_id=first_page.items[-1].id,
        limit=10,
    )
    detail = repository.get_by_id(tenant_id="tenant_northstar", product_id="supplier_product_a")
    foreign = repository.get_by_id(tenant_id="tenant_northstar", product_id="supplier_product_foreign")

    assert [item.id for item in first_page.items] == ["supplier_product_a"]
    assert first_page.has_next_page
    assert [item.id for item in second_page.items] == ["supplier_product_b"]
    assert all(item.id != "supplier_product_newer" for item in (*first_page.items, *second_page.items))
    assert detail is not None
    assert detail.raw_source == {"supplier_sku": "SKU-1"}
    assert foreign is None
