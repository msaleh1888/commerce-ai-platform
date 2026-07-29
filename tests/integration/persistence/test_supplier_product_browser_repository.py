from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from commerce_ai_api.db.base import Base
from commerce_ai_api.db.model_registry import load_persistence_models
from commerce_ai_api.modules.catalog.infrastructure.persistence.models import SupplierProductModel, SupplierProductObservationModel
from commerce_ai_api.modules.catalog.application.dtos import UpsertSupplierProductCommand
from commerce_ai_api.modules.catalog.application.use_cases import UpsertSupplierProductFromImport
from commerce_ai_api.modules.catalog.infrastructure.persistence.repositories import SupplierProductRepository
from commerce_ai_api.modules.audit.infrastructure.persistence.models import SupplierProductLifecycleAuditEventModel
from commerce_ai_api.modules.audit.infrastructure.persistence.repositories import SupplierProductLifecycleAuditRepository
from commerce_ai_api.modules.catalog_ingestion.infrastructure.persistence import models as ingestion_models
from commerce_ai_api.modules.catalog_ingestion.infrastructure.persistence.models import CatalogImportModel, CatalogSourceModel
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
    source_id = f"catalog_source_legacy_{tenant_id}"
    session.add(TenantModel(id=tenant_id, name=tenant_id, slug=tenant_id, created_at=_NOW))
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


def _seed_source_and_import(session: Session, *, tenant_id: str, source_id: str, import_id: str, row_hash: str) -> None:
    if session.get(TenantModel, tenant_id) is None:
        session.add(TenantModel(id=tenant_id, name=tenant_id, slug=tenant_id, created_at=_NOW))
    if session.get(CatalogSourceModel, source_id) is None:
        session.add(
            CatalogSourceModel(
                id=source_id,
                tenant_id=tenant_id,
                normalized_display_name=source_id,
                display_name=source_id,
                active=True,
                created_by_actor_id="user_test",
                create_operation_id=f"operation_{source_id}",
                created_at=_NOW,
            )
        )
    session.add(
        CatalogImportModel(
            id=import_id,
            tenant_id=tenant_id,
            source_id=source_id,
            original_filename=f"{import_id}.csv",
            content_type="text/csv",
            artifact_key=f"imports/{tenant_id}/{source_id}/{import_id}.csv",
            sha256=row_hash * 64,
            byte_size=10,
            accepted_count=0,
            rejected_count=0,
            status="completed",
            operation_id=f"operation_{import_id}",
            correlation_id=f"correlation_{import_id}",
            created_at=_NOW,
            updated_at=_NOW,
        )
    )


def _product(product_id: str, *, tenant_id: str, row: int, updated_at: datetime) -> SupplierProductModel:
    source_id = f"catalog_source_legacy_{tenant_id}"
    return SupplierProductModel(
        id=product_id,
        tenant_id=tenant_id,
        catalog_source_id=source_id,
        normalized_supplier_sku=f"sku-{row}",
        lifecycle_status="unknown",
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
        lifecycle_statuses=("active", "unknown"),
        limit=1,
    )
    second_page = repository.browse(
        tenant_id="tenant_northstar",
        as_of=_NOW,
        last_updated_at=first_page.items[-1].updated_at,
        last_id=first_page.items[-1].id,
        lifecycle_statuses=("active", "unknown"),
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


def test_browser_repository_hides_inactive_by_default_and_includes_it_explicitly() -> None:
    session = _session()
    _seed_import(session, "tenant_northstar")
    active = _product("supplier_product_active", tenant_id="tenant_northstar", row=1, updated_at=_NOW)
    active.lifecycle_status = "active"
    inactive = _product("supplier_product_inactive", tenant_id="tenant_northstar", row=2, updated_at=_NOW)
    inactive.lifecycle_status = "inactive"
    unknown = _product("supplier_product_unknown", tenant_id="tenant_northstar", row=3, updated_at=_NOW)
    unknown.lifecycle_status = "unknown"
    session.add_all([active, inactive, unknown])
    session.commit()
    repository = SupplierProductRepository(session)

    default_page = repository.browse(
        tenant_id="tenant_northstar",
        as_of=_NOW,
        last_updated_at=None,
        last_id=None,
        lifecycle_statuses=("active", "unknown"),
        limit=10,
    )
    explicit_page = repository.browse(
        tenant_id="tenant_northstar",
        as_of=_NOW,
        last_updated_at=None,
        last_id=None,
        lifecycle_statuses=("active", "inactive", "unknown"),
        limit=10,
    )

    assert {item.id for item in default_page.items} == {"supplier_product_active", "supplier_product_unknown"}
    assert {item.id for item in explicit_page.items} == {
        "supplier_product_active",
        "supplier_product_inactive",
        "supplier_product_unknown",
    }


def test_upsert_uses_stable_source_sku_identity_and_preserves_immutable_observations() -> None:
    session = _session()
    _seed_source_and_import(
        session,
        tenant_id="tenant_northstar",
        source_id="catalog_source_main",
        import_id="import_first",
        row_hash="a",
    )
    _seed_source_and_import(
        session,
        tenant_id="tenant_northstar",
        source_id="catalog_source_main",
        import_id="import_second",
        row_hash="b",
    )
    session.commit()
    repository = SupplierProductRepository(session)

    repository.upsert_from_import(
        UpsertSupplierProductCommand(
            tenant_id="tenant_northstar",
            catalog_source_id="catalog_source_main",
            import_id="import_first",
            source_row_number=1,
            supplier_sku=" Sku  1 ",
            title="Trail Shoe",
            brand=None,
            category=None,
            price=Decimal("89.99"),
            currency="USD",
            gtin=None,
            manufacturer_part_number=None,
            lifecycle_status="unknown",
            raw_source={"supplier_sku": " Sku  1 ", "title": "Trail Shoe"},
            provenance={"mappingVersion": "m4_supplier_v1", "sourceRowNumber": 1},
            operation_id="operation_first",
            correlation_id="correlation_first",
        )
    )
    repository.upsert_from_import(
        UpsertSupplierProductCommand(
            tenant_id="tenant_northstar",
            catalog_source_id="catalog_source_main",
            import_id="import_second",
            source_row_number=1,
            supplier_sku="sku 1",
            title="Trail Shoe Updated",
            brand=None,
            category=None,
            price=Decimal("99.99"),
            currency="USD",
            gtin=None,
            manufacturer_part_number=None,
            lifecycle_status="active",
            raw_source={"supplier_sku": "sku 1", "title": "Trail Shoe Updated"},
            provenance={"mappingVersion": "m4_supplier_v1", "sourceRowNumber": 1},
            operation_id="operation_second",
            correlation_id="correlation_second",
        )
    )
    session.commit()

    products = session.query(SupplierProductModel).all()
    observations = session.query(SupplierProductObservationModel).all()

    assert len(products) == 1
    assert products[0].catalog_source_id == "catalog_source_main"
    assert products[0].normalized_supplier_sku == "sku 1"
    assert products[0].title == "Trail Shoe Updated"
    assert products[0].lifecycle_status == "active"
    assert len(observations) == 2
    assert {observation.import_id for observation in observations} == {"import_first", "import_second"}


def test_supplier_product_lifecycle_audit_is_idempotent_and_only_for_effective_changes() -> None:
    session = _session()
    _seed_source_and_import(
        session,
        tenant_id="tenant_northstar",
        source_id="catalog_source_main",
        import_id="import_first",
        row_hash="a",
    )
    _seed_source_and_import(
        session,
        tenant_id="tenant_northstar",
        source_id="catalog_source_main",
        import_id="import_second",
        row_hash="b",
    )
    session.commit()
    upsert = UpsertSupplierProductFromImport(
        SupplierProductRepository(session),
        SupplierProductLifecycleAuditRepository(session),
    )
    command = UpsertSupplierProductCommand(
        tenant_id="tenant_northstar",
        catalog_source_id="catalog_source_main",
        import_id="import_first",
        source_row_number=1,
        supplier_sku="SKU-1",
        title="Trail Shoe",
        brand=None,
        category=None,
        price=Decimal("89.99"),
        currency="USD",
        gtin=None,
        manufacturer_part_number=None,
        lifecycle_status="active",
        raw_source={"supplier_sku": "SKU-1"},
        provenance={"mappingVersion": "m4_supplier_v1", "sourceRowNumber": 1},
        operation_id="operation_first",
        correlation_id="correlation_first",
    )

    upsert.execute(command)
    upsert.execute(command)
    upsert.execute(
        UpsertSupplierProductCommand(
            tenant_id="tenant_northstar",
            catalog_source_id="catalog_source_main",
            import_id="import_second",
            source_row_number=1,
            supplier_sku="SKU-1",
            title="Trail Shoe Refreshed",
            brand=None,
            category=None,
            price=Decimal("89.99"),
            currency="USD",
            gtin=None,
            manufacturer_part_number=None,
            lifecycle_status="active",
            raw_source={"supplier_sku": "SKU-1"},
            provenance={"mappingVersion": "m4_supplier_v1", "sourceRowNumber": 1},
            operation_id="operation_second",
            correlation_id="correlation_second",
        )
    )
    session.commit()

    events = session.query(SupplierProductLifecycleAuditEventModel).all()
    assert len(events) == 1
    assert len(events[0].id) <= 64
    assert events[0].tenant_id == "tenant_northstar"
    assert events[0].catalog_source_id == "catalog_source_main"
    assert events[0].prior_status is None
    assert events[0].new_status == "active"
    assert events[0].import_id == "import_first"
    assert events[0].source_row_number == 1
    assert events[0].operation_id == "operation_first"
    assert "supplier_sku" not in events[0].__dict__


def test_supplier_product_lifecycle_status_change_is_a_single_audited_transition() -> None:
    session = _session()
    _seed_source_and_import(
        session,
        tenant_id="tenant_northstar",
        source_id="catalog_source_main",
        import_id="import_first",
        row_hash="a",
    )
    _seed_source_and_import(
        session,
        tenant_id="tenant_northstar",
        source_id="catalog_source_main",
        import_id="import_second",
        row_hash="b",
    )
    session.commit()
    upsert = UpsertSupplierProductFromImport(
        SupplierProductRepository(session),
        SupplierProductLifecycleAuditRepository(session),
    )
    base = dict(
        tenant_id="tenant_northstar",
        catalog_source_id="catalog_source_main",
        source_row_number=1,
        supplier_sku="SKU-1",
        title="Trail Shoe",
        brand=None,
        category=None,
        price=Decimal("89.99"),
        currency="USD",
        gtin=None,
        manufacturer_part_number=None,
        raw_source={"supplier_sku": "SKU-1"},
        provenance={"mappingVersion": "m4_supplier_v1", "sourceRowNumber": 1},
    )

    upsert.execute(
        UpsertSupplierProductCommand(
            **base,
            import_id="import_first",
            lifecycle_status="active",
            operation_id="operation_first",
            correlation_id="correlation_first",
        )
    )
    changed = UpsertSupplierProductCommand(
        **base,
        import_id="import_second",
        lifecycle_status="inactive",
        operation_id="operation_second",
        correlation_id="correlation_second",
    )
    upsert.execute(changed)
    upsert.execute(changed)
    session.commit()

    events = session.query(SupplierProductLifecycleAuditEventModel).order_by(
        SupplierProductLifecycleAuditEventModel.created_at
    ).all()
    assert [(event.prior_status, event.new_status) for event in events] == [(None, "active"), ("active", "inactive")]
    assert events[1].operation_id == "operation_second"
    assert events[1].correlation_id == "correlation_second"
