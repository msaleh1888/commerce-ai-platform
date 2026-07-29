from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from commerce_ai_api.api.dependencies.auth import get_db_session
from commerce_ai_api.api.routes.imports import create_import_use_case
from commerce_ai_api.core.import_wiring import build_create_import
from commerce_ai_api.db.base import Base
from commerce_ai_api.main import create_app
from commerce_ai_api.modules.catalog.application.dtos import UpsertSupplierProductCommand
from commerce_ai_api.modules.catalog.infrastructure.persistence.repositories import SupplierProductRepository
from commerce_ai_api.modules.catalog_ingestion.infrastructure.providers.memory_artifact_storage import (
    InMemoryImportArtifactStorage,
)
from commerce_ai_api.modules.identity.domain.entities import User
from commerce_ai_api.modules.identity.domain.passwords import hash_password
from commerce_ai_api.modules.identity.infrastructure.persistence import models as identity_models
from commerce_ai_api.modules.identity.infrastructure.persistence.repositories import UserRepository
from commerce_ai_api.modules.catalog_ingestion.infrastructure.persistence import models as import_models
from commerce_ai_api.modules.tenancy.domain.entities import Membership, Tenant
from commerce_ai_api.modules.tenancy.domain.roles import Role
from commerce_ai_api.modules.tenancy.infrastructure.persistence import models as tenancy_models
from commerce_ai_api.modules.tenancy.infrastructure.persistence.repositories import MembershipRepository, TenantRepository


_ = (identity_models, tenancy_models, import_models)
_NOW = datetime(2026, 7, 20, tzinfo=UTC)
_PASSWORD = "local-only-test-password"


class UnavailableTestPublisher:
    def publish_process_import(self, **_kwargs) -> None:
        raise RuntimeError("deterministic test broker failure")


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
        return build_create_import(
            session,
            artifact_storage=storage,
            task_publisher=UnavailableTestPublisher(),
        )

    app.dependency_overrides[get_db_session] = override_db_session
    app.dependency_overrides[create_import_use_case] = override_create_import_use_case
    return TestClient(app), session


def _seed_identity(session: Session, *, role: Role = Role.CATALOG_MANAGER) -> None:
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
            role=role,
            is_active=True,
            created_at=_NOW,
        ),
        tenant_id="tenant_northstar",
    )
    session.commit()


def _login(client: TestClient) -> None:
    response = client.post(
        "/auth/login",
        json={"email": "nora.manager@northstar.example", "password": _PASSWORD},
    )
    assert response.status_code == 200


def _create_source(client: TestClient, name: str = "Northstar Main Supplier") -> dict:
    response = client.post(
        "/imports/sources",
        json={"displayName": name, "operationId": f"operation_source_{name.lower().replace(' ', '_')}"},
    )
    assert response.status_code == 201
    return response.json()


def test_unsupported_import_upload_is_rejected_safely() -> None:
    client, session = _client()
    _seed_identity(session)
    _login(client)
    source = _create_source(client)

    response = client.post(
        "/imports",
        data={"catalogSourceId": source["id"]},
        files={"file": ("products.txt", b"not a catalog", "text/plain")},
    )

    assert response.status_code == 415
    assert response.json() == {
        "code": "unsupported_import_media_type",
        "message": "Catalog imports accept CSV or JSON files only.",
    }


def test_browser_csv_mime_alias_is_normalized_to_the_catalog_csv_contract() -> None:
    client, session = _client()
    _seed_identity(session)
    _login(client)
    source = _create_source(client)

    response = client.post(
        "/imports",
        data={"catalogSourceId": source["id"]},
        files={
            "file": (
                "products.csv",
                b"supplier_sku,title,price,currency\nSKU-1,Trail Shoe,89.99,USD\n",
                "application/vnd.ms-excel",
            )
        },
    )

    assert response.status_code == 202
    stored_import = session.scalar(select(import_models.CatalogImportModel))
    assert stored_import is not None
    assert stored_import.content_type == "text/csv"


def test_invalid_json_import_is_rejected_before_reservation_or_storage() -> None:
    client, session = _client()
    _seed_identity(session)
    _login(client)
    source = _create_source(client)

    response = client.post(
        "/imports",
        data={"catalogSourceId": source["id"]},
        files={"file": ("products.json", b'{"supplier_sku":"SKU-1"}', "application/json")},
    )

    assert response.status_code == 422
    assert response.json() == {
        "code": "invalid_import_content",
        "message": "JSON catalog imports must be an array of objects.",
    }
    assert session.scalar(select(import_models.CatalogImportModel)) is None


def test_non_comma_delimited_csv_is_rejected_before_reservation_or_storage() -> None:
    client, session = _client()
    _seed_identity(session)
    _login(client)
    source = _create_source(client)

    response = client.post(
        "/imports",
        data={"catalogSourceId": source["id"]},
        files={
            "file": (
                "products.csv",
                b"supplier_sku;title;price;currency\nSKU-1;Trail Shoe;89.99;USD\n",
                "text/csv",
            )
        },
    )

    assert response.status_code == 422
    assert response.json() == {
        "code": "invalid_import_content",
        "message": "CSV catalog imports require supplier_sku, title, price, and currency headers.",
    }
    assert session.scalar(select(import_models.CatalogImportModel)) is None


def test_denied_role_cannot_upload_import() -> None:
    client, session = _client()
    _seed_identity(session, role=Role.VIEWER)
    _login(client)

    response = client.post(
        "/imports",
        data={"catalogSourceId": "catalog_source_unavailable"},
        files={"file": ("products.csv", b"supplier_sku,title,price,currency\nSKU-1,Trail Shoe,89.99,USD\n", "text/csv")},
    )

    assert response.status_code == 403


def test_catalog_manager_upload_creates_one_queued_import_with_an_outbox_record() -> None:
    client, session = _client()
    _seed_identity(session)
    _login(client)
    source = _create_source(client)

    response = client.post(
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

    assert response.status_code == 202
    body = response.json()
    assert body["tenantId"] == "tenant_northstar"
    assert body["status"] == "queued"

    stored_import = session.scalar(select(import_models.CatalogImportModel))
    assert stored_import is not None
    assert stored_import.tenant_id == "tenant_northstar"
    assert stored_import.status == "queued"
    assert stored_import.artifact_key.endswith(stored_import.sha256)

    artifact = session.scalar(select(import_models.ImportArtifactModel))
    assert artifact is not None
    assert artifact.import_id == stored_import.id
    assert artifact.provider_version_id
    assert artifact.byte_size == 61

    audit_event = session.scalar(select(import_models.ImportLifecycleAuditEventModel))
    assert audit_event is not None
    assert audit_event.import_id == stored_import.id
    assert audit_event.event_type == "import_queued"

    outbox = session.scalar(select(import_models.ImportDispatchOutboxModel))
    assert outbox is not None
    assert outbox.import_id == stored_import.id
    assert outbox.tenant_id == "tenant_northstar"
    assert outbox.status == "pending"


def test_import_upload_requires_active_catalog_source_selection() -> None:
    client, session = _client()
    _seed_identity(session)
    _login(client)

    response = client.post(
        "/imports",
        files={
            "file": (
                "northstar-products.csv",
                b"supplier_sku,title,price,currency\nSKU-1,Trail Shoe,89.99,USD\n",
                "text/csv",
            )
        },
    )

    assert response.status_code == 422
    assert response.json() == {
        "code": "catalog_source_required",
        "message": "Select an active catalog source before uploading.",
    }
    assert session.scalar(select(import_models.CatalogImportModel)) is None


def test_import_upload_persists_selected_active_catalog_source() -> None:
    client, session = _client()
    _seed_identity(session)
    _login(client)
    source = client.post(
        "/imports/sources",
        json={"displayName": "Northstar Main Supplier", "operationId": "operation_source_main"},
    ).json()

    response = client.post(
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

    assert response.status_code == 202
    stored_import = session.scalar(select(import_models.CatalogImportModel))
    assert stored_import is not None
    assert stored_import.source_id == source["id"]
    assert f"/{source['id']}/" in stored_import.artifact_key


def test_import_upload_rejects_inactive_catalog_source_without_reservation() -> None:
    client, session = _client()
    _seed_identity(session)
    _login(client)
    source = client.post(
        "/imports/sources",
        json={"displayName": "Northstar Main Supplier", "operationId": "operation_source_main"},
    ).json()
    stored_source = session.get(import_models.CatalogSourceModel, source["id"])
    assert stored_source is not None
    stored_source.active = False
    session.commit()

    response = client.post(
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

    assert response.status_code == 404
    assert response.json()["code"] == "catalog_source_not_found"
    assert session.scalar(select(import_models.CatalogImportModel)) is None


def test_import_upload_rejects_foreign_catalog_source_without_reservation() -> None:
    client, session = _client()
    _seed_identity(session)
    now = datetime.now(UTC)
    TenantRepository(session).upsert(
        Tenant(id="tenant_acme", name="Acme Goods", slug="acme-goods", created_at=now)
    )
    session.add(
        import_models.CatalogSourceModel(
            id="catalog_source_acme",
            tenant_id="tenant_acme",
            normalized_display_name="acme supplier",
            display_name="Acme Supplier",
            active=True,
            created_by_actor_id="user_acme",
            create_operation_id="operation_acme_source",
            created_at=now,
        )
    )
    session.commit()
    _login(client)

    response = client.post(
        "/imports",
        data={"catalogSourceId": "catalog_source_acme"},
        files={
            "file": (
                "northstar-products.csv",
                b"supplier_sku,title,price,currency\nSKU-1,Trail Shoe,89.99,USD\n",
                "text/csv",
            )
        },
    )

    assert response.status_code == 404
    assert response.json()["code"] == "catalog_source_not_found"
    assert session.scalar(select(import_models.CatalogImportModel)) is None


def test_catalog_manager_creates_and_lists_active_catalog_sources_for_tenant() -> None:
    client, session = _client()
    _seed_identity(session)
    _login(client)

    created = client.post(
        "/imports/sources",
        json={"displayName": "  Northstar Main Supplier  ", "operationId": "operation_source_main"},
    )
    listed = client.get("/imports/sources")

    assert created.status_code == 201
    created_body = created.json()
    assert created_body["tenantId"] == "tenant_northstar"
    assert created_body["displayName"] == "Northstar Main Supplier"
    assert created_body["active"] is True

    assert listed.status_code == 200
    assert listed.json() == {"items": [created_body]}
    stored_source = session.scalar(select(import_models.CatalogSourceModel))
    assert stored_source is not None
    assert stored_source.tenant_id == "tenant_northstar"
    assert stored_source.normalized_display_name == "northstar main supplier"


def test_catalog_source_create_is_idempotent_for_operation_and_normalized_name() -> None:
    client, session = _client()
    _seed_identity(session)
    _login(client)

    first = client.post(
        "/imports/sources",
        json={"displayName": "Northstar Main Supplier", "operationId": "operation_source_main"},
    )
    operation_replay = client.post(
        "/imports/sources",
        json={"displayName": "Northstar Main Supplier", "operationId": "operation_source_main"},
    )
    name_replay = client.post(
        "/imports/sources",
        json={"displayName": " northstar   MAIN supplier ", "operationId": "operation_source_retry"},
    )

    assert first.status_code == 201
    assert operation_replay.json()["id"] == first.json()["id"]
    assert name_replay.json()["id"] == first.json()["id"]
    assert len(session.scalars(select(import_models.CatalogSourceModel)).all()) == 1


def test_inactive_catalog_sources_are_hidden_from_default_listing() -> None:
    client, session = _client()
    _seed_identity(session)
    _login(client)
    created = client.post(
        "/imports/sources",
        json={"displayName": "Northstar Main Supplier", "operationId": "operation_source_main"},
    )
    stored_source = session.get(import_models.CatalogSourceModel, created.json()["id"])
    assert stored_source is not None
    stored_source.active = False
    session.commit()

    active_only = client.get("/imports/sources")
    all_sources = client.get("/imports/sources?activeOnly=false")

    assert active_only.status_code == 200
    assert active_only.json() == {"items": []}
    assert all_sources.status_code == 200
    assert [source["id"] for source in all_sources.json()["items"]] == [created.json()["id"]]


def test_denied_role_cannot_create_catalog_source() -> None:
    client, session = _client()
    _seed_identity(session, role=Role.VIEWER)
    _login(client)

    response = client.post(
        "/imports/sources",
        json={"displayName": "Northstar Main Supplier", "operationId": "operation_source_main"},
    )

    assert response.status_code == 403
    assert session.scalar(select(import_models.CatalogSourceModel)) is None


def test_exact_same_tenant_upload_returns_existing_import_without_creating_new_durable_work() -> None:
    client, session = _client()
    _seed_identity(session)
    _login(client)
    source = _create_source(client)
    upload = (
        "northstar-products.csv",
        b"supplier_sku,title,price,currency\nSKU-1,Trail Shoe,89.99,USD\n",
        "text/csv",
    )

    created = client.post("/imports", data={"catalogSourceId": source["id"]}, files={"file": upload})
    replay = client.post("/imports", data={"catalogSourceId": source["id"]}, files={"file": upload})

    assert created.status_code == 202
    assert replay.status_code == 409
    assert replay.json() == {
        "code": "duplicate_import_content",
        "message": "This catalog was already imported. Showing the existing import.",
        "importId": created.json()["id"],
        "status": "queued",
    }
    assert len(session.scalars(select(import_models.CatalogImportModel)).all()) == 1
    assert len(session.scalars(select(import_models.ImportArtifactModel)).all()) == 1
    assert len(session.scalars(select(import_models.ImportLifecycleAuditEventModel)).all()) == 1
    assert len(session.scalars(select(import_models.ImportDispatchOutboxModel)).all()) == 1


def test_import_detail_returns_a_bounded_keyset_product_page() -> None:
    client, session = _client()
    _seed_identity(session)
    _login(client)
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
    import_id = upload.json()["id"]
    products = SupplierProductRepository(session)
    for row_number in range(1, 4):
        products.upsert_from_import(
            UpsertSupplierProductCommand(
                tenant_id="tenant_northstar",
                catalog_source_id=source["id"],
                import_id=import_id,
                source_row_number=row_number,
                supplier_sku=f"SKU-{row_number}",
                title=f"Product {row_number}",
                brand=None,
                category=None,
                price=Decimal("10.00"),
                currency="USD",
                gtin=None,
                manufacturer_part_number=None,
                raw_source={"supplier_sku": f"SKU-{row_number}"},
                provenance={"sourceRowNumber": row_number},
                operation_id=f"operation_seed_{row_number}",
                correlation_id=f"correlation_seed_{row_number}",
            )
        )
    session.commit()

    response = client.get(f"/imports/{import_id}?limit=2")

    assert response.status_code == 200
    page = response.json()["productsPage"]
    assert [item["sourceRowNumber"] for item in page["items"]] == [1, 2]
    assert {item["catalogSourceDisplayName"] for item in page["items"]} == {source["displayName"]}
    assert page["nextAfterRow"] == 2
    assert page["limit"] == 2
