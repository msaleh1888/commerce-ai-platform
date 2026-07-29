from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta

import pytest
from celery.exceptions import Retry
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session, sessionmaker

from commerce_ai_api.api.dependencies.auth import get_db_session
from commerce_ai_api.api.routes.imports import create_import_use_case
from commerce_ai_api.core.import_wiring import build_create_import, build_process_import
from commerce_ai_api.db.base import Base
from commerce_ai_api.main import create_app
from commerce_ai_api.modules.catalog.infrastructure.persistence import models as catalog_models
from commerce_ai_api.modules.catalog_ingestion.application.errors import (
    ImportProcessingLeaseActiveError,
    ImportProcessingTransientError,
)
from commerce_ai_api.modules.catalog_ingestion.infrastructure.persistence import models as import_models
from commerce_ai_api.modules.catalog_ingestion.infrastructure.persistence.repositories import CatalogImportRepository
from commerce_ai_api.modules.catalog_ingestion.infrastructure.providers.memory_artifact_storage import (
    InMemoryImportArtifactStorage,
)
from commerce_ai_api.modules.identity.domain.entities import User
from commerce_ai_api.modules.identity.domain.passwords import hash_password
from commerce_ai_api.modules.identity.infrastructure.persistence import models as identity_models
from commerce_ai_api.modules.identity.infrastructure.persistence.repositories import UserRepository
from commerce_ai_api.modules.tenancy.domain.entities import Membership, Tenant
from commerce_ai_api.modules.tenancy.domain.roles import Role
from commerce_ai_api.modules.tenancy.infrastructure.persistence import models as tenancy_models
from commerce_ai_api.modules.tenancy.infrastructure.persistence.repositories import MembershipRepository, TenantRepository
from commerce_ai_worker.core.config import get_worker_settings
from commerce_ai_worker.tasks import imports as import_tasks
from commerce_ai_worker.tasks.imports import process_import


_ = (catalog_models, identity_models, import_models, tenancy_models)
_NOW = datetime(2026, 7, 20, tzinfo=UTC)
_PASSWORD = "local-only-test-password"


class AcceptedTestPublisher:
    def publish_process_import(self, **_kwargs) -> None:
        return None


def _client(database_url: str) -> tuple[TestClient, Session, InMemoryImportArtifactStorage]:
    engine = create_engine(database_url)
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, expire_on_commit=False)
    session = session_factory()
    app = create_app()

    def override_db_session() -> Iterator[Session]:
        yield session

    storage = InMemoryImportArtifactStorage()

    def override_create_import_use_case():
        return build_create_import(
            session,
            artifact_storage=storage,
            task_publisher=AcceptedTestPublisher(),
        )

    app.dependency_overrides[get_db_session] = override_db_session
    app.dependency_overrides[create_import_use_case] = override_create_import_use_case
    return TestClient(app), session, storage


def _seed_identity(session: Session) -> None:
    TenantRepository(session).upsert(
        Tenant(id="tenant_northstar", name="Northstar Retail", slug="northstar-retail", created_at=_NOW)
    )
    UserRepository(session).upsert(
        User(
            id="user_nora",
            email="nora.manager@northstar.example",
            display_name="Nora Patel",
            password_hash=hash_password(_PASSWORD),
            is_active=True,
            created_at=_NOW,
        )
    )
    MembershipRepository(session).upsert(
        Membership(
            id="membership_nora_northstar",
            tenant_id="tenant_northstar",
            user_id="user_nora",
            role=Role.CATALOG_MANAGER,
            is_active=True,
            created_at=_NOW,
        ),
        tenant_id="tenant_northstar",
    )
    session.commit()


def _create_source(client: TestClient) -> dict:
    response = client.post(
        "/imports/sources",
        json={"displayName": "Northstar Main Supplier", "operationId": "operation_source_main"},
    )
    assert response.status_code == 201
    return response.json()


def test_process_import_completes_one_tenant_scoped_supplier_product_on_duplicate_delivery(tmp_path, monkeypatch) -> None:
    database_url = f"sqlite+pysqlite:///{tmp_path / 'worker-import.db'}"
    monkeypatch.setenv("COMMERCE_AI_WORKER_DATABASE_URL", database_url)
    get_worker_settings.cache_clear()
    client, session, storage = _client(database_url)
    monkeypatch.setattr(
        import_tasks,
        "resolve_process_import_use_case",
        lambda db_session: build_process_import(db_session, artifact_storage=storage),
    )
    _seed_identity(session)
    login = client.post("/auth/login", json={"email": "nora.manager@northstar.example", "password": _PASSWORD})
    assert login.status_code == 200
    source = _create_source(client)
    upload = client.post(
        "/imports",
        data={"catalogSourceId": source["id"]},
        files={
            "file": (
                "northstar-products.csv",
                b"supplier_sku,title,brand,category,price,currency,gtin,mpn\n"
                b"SKU-1,Trail Shoe,Northstar,Footwear,89.99,USD,1234567890123,MPN-1\n",
                "text/csv",
            )
        },
    )
    assert upload.status_code == 202
    import_id = upload.json()["id"]
    stored_import = session.get(import_models.CatalogImportModel, import_id)
    assert stored_import is not None

    first = process_import.run(
        import_id=import_id,
        tenant_id="tenant_northstar",
        operation_id=stored_import.operation_id,
        correlation_id=stored_import.correlation_id,
    )
    second = process_import.run(
        import_id=import_id,
        tenant_id="tenant_northstar",
        operation_id=stored_import.operation_id,
        correlation_id=stored_import.correlation_id,
    )

    assert first == {"importId": import_id, "tenantId": "tenant_northstar", "status": "completed", "acceptedCount": 1}
    assert second == first
    assert session.scalar(select(func.count()).select_from(catalog_models.SupplierProductModel)) == 1
    assert session.scalar(
        select(func.count()).select_from(import_models.ImportLifecycleAuditEventModel).where(
            import_models.ImportLifecycleAuditEventModel.event_type == "import_completed"
        )
    ) == 1
    product = session.scalar(select(catalog_models.SupplierProductModel))
    assert product is not None
    assert product.tenant_id == "tenant_northstar"
    assert product.supplier_sku == "SKU-1"
    assert product.raw_source["mpn"] == "MPN-1"
    assert product.provenance["mappingVersion"] == "m4_supplier_v1"


def test_active_processing_lease_retries_without_duplicate_effective_work(tmp_path, monkeypatch) -> None:
    database_url = f"sqlite+pysqlite:///{tmp_path / 'worker-import-claim.db'}"
    monkeypatch.setenv("COMMERCE_AI_WORKER_DATABASE_URL", database_url)
    get_worker_settings.cache_clear()
    client, session, storage = _client(database_url)
    monkeypatch.setattr(
        import_tasks,
        "resolve_process_import_use_case",
        lambda db_session: build_process_import(db_session, artifact_storage=storage),
    )
    _seed_identity(session)
    assert client.post("/auth/login", json={"email": "nora.manager@northstar.example", "password": _PASSWORD}).status_code == 200
    source = _create_source(client)
    upload = client.post(
        "/imports",
        data={"catalogSourceId": source["id"]},
        files={
            "file": (
                "northstar-products.csv",
                b"supplier_sku,title,price,currency\nSKU-1,Trail Shoe,89.99,USD\n",
                "text/csv",
            )
        },
    )
    assert upload.status_code == 202
    import_id = upload.json()["id"]
    stored_import = session.get(import_models.CatalogImportModel, import_id)
    assert stored_import is not None

    assert CatalogImportRepository(session).mark_processing_once(
        import_id=import_id,
        tenant_id="tenant_northstar",
        actor_id="another_worker",
        operation_id=stored_import.operation_id,
    )
    session.commit()

    def retry_task(*, exc: Exception, countdown: int) -> None:
        raise Retry(exc=exc, when=countdown)

    monkeypatch.setattr(process_import, "retry", retry_task)
    with pytest.raises(Retry) as retry:
        process_import.run(
            import_id=import_id,
            tenant_id="tenant_northstar",
            operation_id=stored_import.operation_id,
            correlation_id=stored_import.correlation_id,
        )

    assert retry.value.when == 300
    assert isinstance(retry.value.exc, ImportProcessingLeaseActiveError)
    assert session.scalar(select(func.count()).select_from(catalog_models.SupplierProductModel)) == 0


def test_transient_processing_error_retries_without_marking_the_import_terminal(monkeypatch) -> None:
    @contextmanager
    def fake_worker_session():
        yield object()

    class TransientUseCase:
        def execute(self, _command):
            raise ImportProcessingTransientError("artifact storage unavailable", retry_after_seconds=30)

    def retry_task(*, exc: Exception, countdown: int) -> None:
        raise Retry(exc=exc, when=countdown)

    monkeypatch.setattr(import_tasks, "worker_db_session", fake_worker_session)
    monkeypatch.setattr(import_tasks, "resolve_process_import_use_case", lambda _session: TransientUseCase())
    monkeypatch.setattr(process_import, "retry", retry_task)

    with pytest.raises(Retry) as retry:
        process_import.run(
            import_id="import_transient",
            tenant_id="tenant_northstar",
            operation_id="operation_transient",
            correlation_id="correlation_transient",
        )

    assert retry.value.when == 30
    assert isinstance(retry.value.exc, ImportProcessingTransientError)


def test_permanent_processing_error_marks_the_whole_import_failed(tmp_path, monkeypatch) -> None:
    database_url = f"sqlite+pysqlite:///{tmp_path / 'worker-import-failure.db'}"
    monkeypatch.setenv("COMMERCE_AI_WORKER_DATABASE_URL", database_url)
    get_worker_settings.cache_clear()
    client, session, storage = _client(database_url)
    monkeypatch.setattr(
        import_tasks,
        "resolve_process_import_use_case",
        lambda db_session: build_process_import(db_session, artifact_storage=storage),
    )
    _seed_identity(session)
    assert client.post("/auth/login", json={"email": "nora.manager@northstar.example", "password": _PASSWORD}).status_code == 200
    source = _create_source(client)
    upload = client.post(
        "/imports",
        data={"catalogSourceId": source["id"]},
        files={
            "file": (
                "invalid-price.csv",
                b"supplier_sku,title,price,currency\nSKU-1,Trail Shoe,not-a-price,USD\n",
                "text/csv",
            )
        },
    )
    assert upload.status_code == 202
    import_id = upload.json()["id"]
    stored_import = session.get(import_models.CatalogImportModel, import_id)
    assert stored_import is not None

    result = process_import.run(
        import_id=import_id,
        tenant_id="tenant_northstar",
        operation_id=stored_import.operation_id,
        correlation_id=stored_import.correlation_id,
    )

    session.expire_all()
    failed_import = session.get(import_models.CatalogImportModel, import_id)
    assert result["status"] == "failed"
    assert failed_import.status == "failed"
    assert session.scalar(select(func.count()).select_from(catalog_models.SupplierProductModel)) == 0
    assert session.scalar(
        select(func.count()).select_from(import_models.ImportLifecycleAuditEventModel).where(
            import_models.ImportLifecycleAuditEventModel.event_type == "import_failed"
        )
    ) == 1


def test_invalid_availability_status_is_a_safe_row_rejection_and_mixed_import_is_partial(tmp_path, monkeypatch) -> None:
    database_url = f"sqlite+pysqlite:///{tmp_path / 'worker-import-partial-availability.db'}"
    monkeypatch.setenv("COMMERCE_AI_WORKER_DATABASE_URL", database_url)
    get_worker_settings.cache_clear()
    client, session, storage = _client(database_url)
    monkeypatch.setattr(
        import_tasks,
        "resolve_process_import_use_case",
        lambda db_session: build_process_import(db_session, artifact_storage=storage),
    )
    _seed_identity(session)
    assert client.post("/auth/login", json={"email": "nora.manager@northstar.example", "password": _PASSWORD}).status_code == 200
    source = _create_source(client)
    upload = client.post(
        "/imports",
        data={"catalogSourceId": source["id"]},
        files={
            "file": (
                "mixed-availability.csv",
                b"supplier_sku,title,price,currency,availability_status\n"
                b"SKU-A,Active Shoe,89.99,USD,active\n"
                b"SKU-X,Invalid Shoe,79.99,USD,retired\n"
                b"SKU-U,Unknown Shoe,69.99,USD,\n",
                "text/csv",
            )
        },
    )
    assert upload.status_code == 202
    import_id = upload.json()["id"]
    stored_import = session.get(import_models.CatalogImportModel, import_id)
    assert stored_import is not None

    result = process_import.run(
        import_id=import_id,
        tenant_id="tenant_northstar",
        operation_id=stored_import.operation_id,
        correlation_id=stored_import.correlation_id,
    )

    session.expire_all()
    partial_import = session.get(import_models.CatalogImportModel, import_id)
    assert result == {"importId": import_id, "tenantId": "tenant_northstar", "status": "partial", "acceptedCount": 2}
    assert partial_import.status == "partial"
    assert partial_import.accepted_count == 2
    assert partial_import.rejected_count == 1
    assert session.scalar(select(func.count()).select_from(catalog_models.SupplierProductModel)) == 2
    assert session.scalar(
        select(func.count()).select_from(import_models.ImportRowOutcomeModel).where(
            import_models.ImportRowOutcomeModel.import_id == import_id,
            import_models.ImportRowOutcomeModel.outcome == "rejected",
            import_models.ImportRowOutcomeModel.reason_code == "unsupported_availability_status",
        )
    ) == 1
    detail = client.get(f"/imports/{import_id}")
    assert detail.status_code == 200
    assert detail.json()["rowFailures"] == [
        {
            "sourceRowNumber": 2,
            "reasonCode": "unsupported_availability_status",
            "evidenceReference": "row:2",
        }
    ]
    assert "retired" not in str(detail.json()["rowFailures"])


def test_all_invalid_availability_rows_fail_with_durable_rejections(tmp_path, monkeypatch) -> None:
    database_url = f"sqlite+pysqlite:///{tmp_path / 'worker-import-invalid-availability.db'}"
    monkeypatch.setenv("COMMERCE_AI_WORKER_DATABASE_URL", database_url)
    get_worker_settings.cache_clear()
    client, session, storage = _client(database_url)
    monkeypatch.setattr(
        import_tasks,
        "resolve_process_import_use_case",
        lambda db_session: build_process_import(db_session, artifact_storage=storage),
    )
    _seed_identity(session)
    assert client.post("/auth/login", json={"email": "nora.manager@northstar.example", "password": _PASSWORD}).status_code == 200
    source = _create_source(client)
    upload = client.post(
        "/imports",
        data={"catalogSourceId": source["id"]},
        files={
            "file": (
                "invalid-availability.csv",
                b"supplier_sku,title,price,currency,availability_status\n"
                b"SKU-X,Invalid Shoe,79.99,USD,retired\n",
                "text/csv",
            )
        },
    )
    assert upload.status_code == 202
    import_id = upload.json()["id"]
    stored_import = session.get(import_models.CatalogImportModel, import_id)
    assert stored_import is not None

    result = process_import.run(
        import_id=import_id,
        tenant_id="tenant_northstar",
        operation_id=stored_import.operation_id,
        correlation_id=stored_import.correlation_id,
    )

    session.expire_all()
    failed_import = session.get(import_models.CatalogImportModel, import_id)
    assert result == {"importId": import_id, "tenantId": "tenant_northstar", "status": "failed", "acceptedCount": 0}
    assert failed_import.status == "failed"
    assert failed_import.accepted_count == 0
    assert failed_import.rejected_count == 1
    assert session.scalar(select(func.count()).select_from(catalog_models.SupplierProductModel)) == 0
    assert session.scalar(select(func.count()).select_from(import_models.ImportRowOutcomeModel)) == 1


def test_redelivery_reclaims_an_expired_processing_lease(tmp_path, monkeypatch) -> None:
    database_url = f"sqlite+pysqlite:///{tmp_path / 'worker-import-stale-lease.db'}"
    monkeypatch.setenv("COMMERCE_AI_WORKER_DATABASE_URL", database_url)
    get_worker_settings.cache_clear()
    client, session, storage = _client(database_url)
    monkeypatch.setattr(
        import_tasks,
        "resolve_process_import_use_case",
        lambda db_session: build_process_import(db_session, artifact_storage=storage),
    )
    _seed_identity(session)
    assert client.post("/auth/login", json={"email": "nora.manager@northstar.example", "password": _PASSWORD}).status_code == 200
    source = _create_source(client)
    upload = client.post(
        "/imports",
        data={"catalogSourceId": source["id"]},
        files={
            "file": (
                "stale-lease.csv",
                b"supplier_sku,title,price,currency\nSKU-1,Trail Shoe,89.99,USD\n",
                "text/csv",
            )
        },
    )
    import_id = upload.json()["id"]
    stored_import = session.get(import_models.CatalogImportModel, import_id)
    assert CatalogImportRepository(session).mark_processing_once(
        import_id=import_id,
        tenant_id="tenant_northstar",
        actor_id="lost_worker",
        operation_id=stored_import.operation_id,
    )
    session.commit()
    stored_import.processing_lease_expires_at = datetime.now(UTC) - timedelta(seconds=1)
    session.commit()

    result = process_import.run(
        import_id=import_id,
        tenant_id="tenant_northstar",
        operation_id=stored_import.operation_id,
        correlation_id=stored_import.correlation_id,
    )

    session.expire_all()
    completed = session.get(import_models.CatalogImportModel, import_id)
    assert result["status"] == "completed"
    assert completed.processing_attempt_count == 2
    assert completed.processing_lease_expires_at is None
    assert session.scalar(select(func.count()).select_from(catalog_models.SupplierProductModel)) == 1
