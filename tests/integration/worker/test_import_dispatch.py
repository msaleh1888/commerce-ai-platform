from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from commerce_ai_api.api.dependencies.auth import get_db_session
from commerce_ai_api.api.routes.imports import create_import_use_case
from commerce_ai_api.db.base import Base
from commerce_ai_api.main import create_app
from commerce_ai_api.db.session import SqlAlchemyUnitOfWork
from commerce_ai_api.modules.catalog_ingestion.application.dtos import CreateImportCommand
from commerce_ai_api.modules.catalog_ingestion.application.use_cases import (
    CreateImport,
    DispatchDueImportOutbox,
    DispatchPendingImportOutbox,
)
from commerce_ai_api.modules.catalog_ingestion.infrastructure.providers.memory_artifact_storage import InMemoryImportArtifactStorage
from commerce_ai_api.modules.catalog_ingestion.infrastructure.persistence import models as import_models
from commerce_ai_api.modules.catalog_ingestion.infrastructure.persistence.repositories import CatalogImportRepository, CatalogSourceRepository
from commerce_ai_api.modules.identity.domain.entities import User
from commerce_ai_api.modules.identity.domain.passwords import hash_password
from commerce_ai_api.modules.identity.infrastructure.persistence import models as identity_models
from commerce_ai_api.modules.identity.infrastructure.persistence.repositories import UserRepository
from commerce_ai_api.modules.tenancy.domain.entities import Membership, Tenant
from commerce_ai_api.modules.tenancy.domain.roles import Role
from commerce_ai_api.modules.tenancy.infrastructure.persistence import models as tenancy_models
from commerce_ai_api.modules.tenancy.infrastructure.persistence.repositories import MembershipRepository, TenantRepository


_ = (identity_models, import_models, tenancy_models)
_NOW = datetime(2026, 7, 20, tzinfo=UTC)
_PASSWORD = "local-only-test-password"


class RecordingPublisher:
    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.payloads: list[dict[str, str]] = []

    def publish_process_import(
        self, *, import_id: str, tenant_id: str, operation_id: str, correlation_id: str
    ) -> None:
        if self.fail:
            raise RuntimeError("broker unavailable")
        self.payloads.append(
            {
                "import_id": import_id,
                "tenant_id": tenant_id,
                "operation_id": operation_id,
                "correlation_id": correlation_id,
            }
        )


class FailOnceMarkQueuedRepository(CatalogImportRepository):
    def __init__(self, session: Session) -> None:
        super().__init__(session)
        self._fail_once = True

    def mark_queued_with_artifact(self, **kwargs) -> None:
        if self._fail_once:
            self._fail_once = False
            raise RuntimeError("database transition interrupted")
        super().mark_queued_with_artifact(**kwargs)


def _client() -> tuple[TestClient, Session]:
    engine = create_engine(
        "sqlite+pysqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, expire_on_commit=False)
    session = session_factory()
    app = create_app()

    def override_db_session() -> Iterator[Session]:
        yield session

    storage = InMemoryImportArtifactStorage()

    def override_create_import_use_case():
        return CreateImport(
            CatalogImportRepository(session),
            CatalogSourceRepository(session),
            storage,
            SqlAlchemyUnitOfWork(session),
        )

    app.dependency_overrides[get_db_session] = override_db_session
    app.dependency_overrides[create_import_use_case] = override_create_import_use_case
    return TestClient(app), session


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


def _queued_import(client: TestClient, session: Session) -> import_models.ImportDispatchOutboxModel:
    _seed_identity(session)
    login = client.post("/auth/login", json={"email": "nora.manager@northstar.example", "password": _PASSWORD})
    assert login.status_code == 200
    source = client.post(
        "/imports/sources",
        json={"displayName": "Northstar Main Supplier", "operationId": "operation_source_main"},
    ).json()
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
    outbox = session.scalar(select(import_models.ImportDispatchOutboxModel))
    assert outbox is not None
    return outbox


def test_dispatcher_leaves_pending_on_broker_failure_and_marks_successful_dispatch() -> None:
    client, session = _client()
    outbox = _queued_import(client, session)

    failing_dispatcher = DispatchPendingImportOutbox(
        CatalogImportRepository(session), RecordingPublisher(fail=True), SqlAlchemyUnitOfWork(session)
    )
    failed = failing_dispatcher.execute(tenant_id="tenant_northstar")

    session.refresh(outbox)
    assert failed.dispatched_count == 0
    assert failed.pending_count == 1
    assert outbox.status == "pending"
    assert outbox.dispatched_at is None
    assert outbox.attempt_count == 1
    assert outbox.last_error_code == "broker_publish_failed"
    assert outbox.next_attempt_at > outbox.created_at

    outbox.next_attempt_at = datetime.now(UTC) - timedelta(seconds=1)
    session.commit()

    publisher = RecordingPublisher()
    dispatched = DispatchPendingImportOutbox(
        CatalogImportRepository(session), publisher, SqlAlchemyUnitOfWork(session)
    ).execute(tenant_id="tenant_northstar")

    session.refresh(outbox)
    assert dispatched.dispatched_count == 1
    assert dispatched.pending_count == 0
    assert outbox.status == "dispatched"
    assert outbox.dispatched_at is not None
    assert publisher.payloads == [
        {
            "import_id": outbox.import_id,
            "tenant_id": "tenant_northstar",
            "operation_id": outbox.operation_id,
            "correlation_id": outbox.correlation_id,
        }
    ]


def test_create_import_dispatches_its_durable_outbox_after_commit() -> None:
    _, session = _client()
    _seed_identity(session)
    publisher = RecordingPublisher()
    imports = CatalogImportRepository(session)
    dispatcher = DispatchPendingImportOutbox(imports, publisher, SqlAlchemyUnitOfWork(session))
    session.add(
        import_models.CatalogSourceModel(
            id="catalog_source_main",
            tenant_id="tenant_northstar",
            normalized_display_name="northstar main supplier",
            display_name="Northstar Main Supplier",
            active=True,
            created_by_actor_id="user_nora",
            create_operation_id="operation_source_main",
            created_at=_NOW,
        )
    )
    session.commit()
    create_import = CreateImport(
        imports,
        CatalogSourceRepository(session),
        InMemoryImportArtifactStorage(),
        SqlAlchemyUnitOfWork(session),
        dispatcher,
    )

    created = create_import.execute(
        CreateImportCommand(
            tenant_id="tenant_northstar",
            actor_id="user_nora",
            catalog_source_id="catalog_source_main",
            filename="northstar-products.csv",
            content_type="text/csv",
            content=b"supplier_sku,title,price,currency\nSKU-1,Trail Shoe,89.99,USD\n",
            correlation_id="correlation_import_1",
        )
    )

    outbox = session.scalar(select(import_models.ImportDispatchOutboxModel))
    assert outbox is not None
    assert outbox.import_id == created.import_id
    assert outbox.status == "dispatched"
    assert publisher.payloads == [
        {
            "import_id": created.import_id,
            "tenant_id": "tenant_northstar",
            "operation_id": outbox.operation_id,
            "correlation_id": "correlation_import_1",
        }
    ]


def test_dispatch_claim_prevents_a_second_dispatcher_from_publishing_the_same_outbox_record() -> None:
    client, session = _client()
    _queued_import(client, session)
    first_publisher = RecordingPublisher()
    second_publisher = RecordingPublisher()

    first = DispatchPendingImportOutbox(
        CatalogImportRepository(session), first_publisher, SqlAlchemyUnitOfWork(session)
    ).execute(tenant_id="tenant_northstar")
    second = DispatchPendingImportOutbox(
        CatalogImportRepository(session), second_publisher, SqlAlchemyUnitOfWork(session)
    ).execute(tenant_id="tenant_northstar")

    assert first.dispatched_count == 1
    assert second.dispatched_count == 0
    assert len(first_publisher.payloads) == 1
    assert second_publisher.payloads == []


def test_retry_recovers_a_stored_artifact_after_metadata_transition_failure() -> None:
    _, session = _client()
    _seed_identity(session)
    publisher = RecordingPublisher()
    imports = FailOnceMarkQueuedRepository(session)
    storage = InMemoryImportArtifactStorage()
    dispatcher = DispatchPendingImportOutbox(imports, publisher, SqlAlchemyUnitOfWork(session))
    create_import = CreateImport(imports, CatalogSourceRepository(session), storage, SqlAlchemyUnitOfWork(session), dispatcher)
    session.add(
        import_models.CatalogSourceModel(
            id="catalog_source_main",
            tenant_id="tenant_northstar",
            normalized_display_name="northstar main supplier",
            display_name="Northstar Main Supplier",
            active=True,
            created_by_actor_id="user_nora",
            create_operation_id="operation_source_main",
            created_at=_NOW,
        )
    )
    session.commit()
    command = CreateImportCommand(
        tenant_id="tenant_northstar",
        actor_id="user_nora",
        catalog_source_id="catalog_source_main",
        filename="northstar-products.csv",
        content_type="text/csv",
        content=b"supplier_sku,title,price,currency\nSKU-1,Trail Shoe,89.99,USD\n",
        correlation_id="correlation_import_recovery",
    )

    with pytest.raises(RuntimeError, match="database transition interrupted"):
        create_import.execute(command)

    created_reservation = session.scalar(select(import_models.CatalogImportModel))
    assert created_reservation is not None
    assert created_reservation.status == "created"
    recovered = create_import.execute(command)

    assert recovered.import_id == created_reservation.id
    assert session.scalar(select(import_models.CatalogImportModel)).status == "queued"
    assert session.scalar(select(import_models.ImportArtifactModel)).provider_version_id


def test_system_dispatcher_retries_a_bounded_due_batch_across_tenants() -> None:
    client, session = _client()
    outbox = _queued_import(client, session)
    publisher = RecordingPublisher()

    result = DispatchDueImportOutbox(
        CatalogImportRepository(session),
        publisher,
        SqlAlchemyUnitOfWork(session),
    ).execute(batch_size=10)

    session.refresh(outbox)
    assert result.dispatched_count == 1
    assert result.pending_count == 0
    assert outbox.status == "dispatched"
    assert publisher.payloads[0]["tenant_id"] == "tenant_northstar"
