from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from commerce_ai_api.db.base import Base
from commerce_ai_api.modules.catalog.infrastructure.persistence.models import SupplierProductModel
from commerce_ai_api.modules.catalog_ingestion.infrastructure.persistence.models import CatalogImportModel
from commerce_ai_api.modules.catalog_ingestion.infrastructure.persistence.repositories import CatalogImportRepository
from commerce_ai_api.modules.identity.infrastructure.persistence import models as identity_models
from commerce_ai_api.modules.tenancy.infrastructure.persistence.models import TenantModel


_ = identity_models


def _session() -> Session:
    engine = create_engine("sqlite+pysqlite://")

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(dbapi_connection, _connection_record) -> None:
        dbapi_connection.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)
    return Session(engine)


def _catalog_import(*, import_id: str, tenant_id: str, status: str = "queued") -> CatalogImportModel:
    now = datetime.now(UTC)
    return CatalogImportModel(
        id=import_id,
        tenant_id=tenant_id,
        source_id="browser_upload",
        original_filename="catalog.csv",
        content_type="text/csv",
        artifact_key=f"imports/{tenant_id}/{import_id}",
        sha256=("a" if tenant_id == "tenant_a" else "b") * 64,
        byte_size=10,
        accepted_count=0,
        rejected_count=0,
        status=status,
        operation_id=f"operation_{import_id}",
        correlation_id=f"correlation_{import_id}",
        created_at=now,
        updated_at=now,
    )


def test_database_rejects_cross_tenant_supplier_product_provenance() -> None:
    session = _session()
    now = datetime.now(UTC)
    session.add_all(
        [
            TenantModel(id="tenant_a", name="Tenant A", slug="tenant-a", created_at=now),
            TenantModel(id="tenant_b", name="Tenant B", slug="tenant-b", created_at=now),
        ]
    )
    session.commit()
    session.add(_catalog_import(import_id="import_a", tenant_id="tenant_a"))
    session.commit()
    session.add(
        SupplierProductModel(
            id="supplier_product_1",
            tenant_id="tenant_b",
            import_id="import_a",
            source_row_number=1,
            supplier_sku="SKU-1",
            title="Trail Shoe",
            price=Decimal("89.99"),
            currency="USD",
            raw_source={},
            provenance={},
            created_at=now,
            updated_at=now,
        )
    )

    with pytest.raises(IntegrityError):
        session.commit()


def test_database_rejects_unknown_import_status() -> None:
    session = _session()
    now = datetime.now(UTC)
    session.add(TenantModel(id="tenant_a", name="Tenant A", slug="tenant-a", created_at=now))
    session.commit()
    session.add(_catalog_import(import_id="import_a", tenant_id="tenant_a", status="mystery"))

    with pytest.raises(IntegrityError):
        session.commit()


def test_processing_claim_returns_a_durable_attempt_token() -> None:
    session = _session()
    now = datetime.now(UTC)
    session.add(TenantModel(id="tenant_a", name="Tenant A", slug="tenant-a", created_at=now))
    session.commit()
    session.add(_catalog_import(import_id="import_a", tenant_id="tenant_a"))
    session.commit()

    attempt_id = CatalogImportRepository(session).mark_processing_once(
        import_id="import_a",
        tenant_id="tenant_a",
        actor_id="system_worker",
        operation_id="operation_import_a",
    )

    assert isinstance(attempt_id, str)
    assert attempt_id


def test_expired_processing_attempt_is_requeued_with_a_new_operation() -> None:
    session = _session()
    now = datetime.now(UTC)
    session.add(TenantModel(id="tenant_a", name="Tenant A", slug="tenant-a", created_at=now))
    session.commit()
    session.add(_catalog_import(import_id="import_a", tenant_id="tenant_a"))
    session.commit()
    repository = CatalogImportRepository(session)
    original_operation_id = "operation_import_a"
    assert repository.mark_processing_once(
        import_id="import_a", tenant_id="tenant_a", actor_id="system_worker", operation_id=original_operation_id
    )
    stored = session.get(CatalogImportModel, "import_a")
    assert stored is not None
    stored.processing_lease_expires_at = datetime.now(UTC) - timedelta(seconds=1)
    session.commit()

    assert repository.recover_expired_processing(batch_size=10) == 1

    session.refresh(stored)
    assert stored.status == "queued"
    assert stored.operation_id != original_operation_id


def test_stale_processing_attempt_cannot_complete_a_newer_claim() -> None:
    session = _session()
    now = datetime.now(UTC)
    session.add(TenantModel(id="tenant_a", name="Tenant A", slug="tenant-a", created_at=now))
    session.commit()
    session.add(_catalog_import(import_id="import_a", tenant_id="tenant_a"))
    session.commit()
    repository = CatalogImportRepository(session)
    first_attempt = repository.mark_processing_once(
        import_id="import_a", tenant_id="tenant_a", actor_id="worker_a", operation_id="operation_import_a"
    )
    assert first_attempt is not None
    stored = session.get(CatalogImportModel, "import_a")
    assert stored is not None
    stored.processing_lease_expires_at = datetime.now(UTC) - timedelta(seconds=1)
    session.commit()
    second_attempt = repository.mark_processing_once(
        import_id="import_a", tenant_id="tenant_a", actor_id="worker_b", operation_id="operation_import_a"
    )
    assert second_attempt is not None

    assert not repository.mark_completed_once(
        import_id="import_a",
        tenant_id="tenant_a",
        actor_id="worker_a",
        accepted_count=1,
        processing_attempt_id=first_attempt,
    )
    assert repository.mark_completed_once(
        import_id="import_a",
        tenant_id="tenant_a",
        actor_id="worker_b",
        accepted_count=1,
        processing_attempt_id=second_attempt,
    )
