from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from commerce_ai_api.api.dependencies.auth import get_db_session
from commerce_ai_api.db.base import Base
from commerce_ai_api.main import create_app
from commerce_ai_api.modules.catalog.infrastructure.persistence.models import SupplierProductModel
from commerce_ai_api.modules.catalog_ingestion.infrastructure.persistence import models as ingestion_models
from commerce_ai_api.modules.catalog_ingestion.infrastructure.persistence.models import CatalogImportModel, CatalogSourceModel
from commerce_ai_api.modules.identity.domain.entities import User
from commerce_ai_api.modules.identity.domain.passwords import hash_password
from commerce_ai_api.modules.identity.application.errors import AuthorizationDeniedError
from commerce_ai_api.modules.identity.application.use_cases import RequireCapability
from commerce_ai_api.modules.identity.infrastructure.persistence import models as identity_models
from commerce_ai_api.modules.identity.infrastructure.persistence.repositories import UserRepository
from commerce_ai_api.modules.tenancy.domain.entities import Membership, Tenant
from commerce_ai_api.modules.tenancy.domain.roles import Role
from commerce_ai_api.modules.tenancy.infrastructure.persistence import models as tenancy_models
from commerce_ai_api.modules.tenancy.infrastructure.persistence.repositories import MembershipRepository, TenantRepository


_ = (identity_models, tenancy_models, ingestion_models)
_NOW = datetime(2026, 7, 26, 12, 0, tzinfo=UTC)
_PASSWORD = "local-only-test-password"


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

    app.dependency_overrides[get_db_session] = override_db_session
    return TestClient(app), session


def _seed_identity(session: Session, *, tenant_id: str = "tenant_northstar", role: Role = Role.CATALOG_MANAGER) -> None:
    TenantRepository(session).upsert(Tenant(id=tenant_id, name=tenant_id, slug=tenant_id, created_at=_NOW))
    UserRepository(session).upsert(
        User(
            id=f"user_{tenant_id}",
            email=f"{tenant_id}@example.com",
            display_name=tenant_id,
            password_hash=hash_password(_PASSWORD),
            is_active=True,
            created_at=_NOW,
        )
    )
    MembershipRepository(session).upsert(
        Membership(
            id=f"membership_{tenant_id}",
            tenant_id=tenant_id,
            user_id=f"user_{tenant_id}",
            role=role,
            is_active=True,
            created_at=_NOW,
        ),
        tenant_id=tenant_id,
    )
    session.commit()


def _login(client: TestClient, *, tenant_id: str = "tenant_northstar") -> None:
    response = client.post("/auth/login", json={"email": f"{tenant_id}@example.com", "password": _PASSWORD})
    assert response.status_code == 200


def _seed_import(session: Session, tenant_id: str) -> None:
    source_id = f"catalog_source_legacy_{tenant_id}"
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


def _product(product_id: str, *, tenant_id: str, row: int, updated_at: datetime, title: str) -> SupplierProductModel:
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
        title=title,
        brand="Northstar" if tenant_id.endswith("northstar") else "Acme",
        category="Footwear",
        price=Decimal("89.99"),
        currency="USD",
        gtin=None,
        manufacturer_part_number=None,
        raw_source={"supplier_sku": f"SKU-{row}", "title": title},
        provenance={"mappingVersion": "m3_supplier_v1", "sourceRowNumber": row, "importId": f"import_{tenant_id}"},
        created_at=updated_at,
        updated_at=updated_at,
    )


def test_browse_products_is_tenant_scoped_keyset_paginated_and_empty() -> None:
    client, session = _client()
    _seed_identity(session, tenant_id="tenant_northstar")
    _seed_identity(session, tenant_id="tenant_acme")
    _seed_import(session, "tenant_northstar")
    _seed_import(session, "tenant_acme")
    session.add_all(
        [
            _product("supplier_product_old", tenant_id="tenant_northstar", row=1, updated_at=_NOW - timedelta(minutes=2), title="Old Shoe"),
            _product("supplier_product_new", tenant_id="tenant_northstar", row=2, updated_at=_NOW, title="New Shoe"),
            _product("supplier_product_foreign", tenant_id="tenant_acme", row=1, updated_at=_NOW + timedelta(minutes=1), title="Foreign Shoe"),
        ]
    )
    session.commit()
    _login(client, tenant_id="tenant_northstar")

    first_page = client.get("/products?limit=1")

    assert first_page.status_code == 200
    first_body = first_page.json()
    assert [item["id"] for item in first_body["items"]] == ["supplier_product_new"]
    assert "tenantId" not in first_body["items"][0]
    assert first_body["items"][0]["catalogSourceId"] == "catalog_source_legacy_tenant_northstar"
    assert first_body["items"][0]["catalogSourceDisplayName"] == "Browser Upload"
    assert first_body["items"][0]["updatedAt"].endswith("Z")
    assert first_body["nextCursor"]

    second_page = client.get(f"/products?limit=1&cursor={first_body['nextCursor']}")

    assert second_page.status_code == 200
    second_body = second_page.json()
    assert [item["id"] for item in second_body["items"]] == ["supplier_product_old"]
    assert second_body["nextCursor"] is None
    assert all(item["id"] != "supplier_product_foreign" for item in second_body["items"])

    client.post("/auth/logout")
    _login(client, tenant_id="tenant_acme")
    acme_page = client.get("/products?limit=1")

    assert acme_page.status_code == 200
    assert [item["id"] for item in acme_page.json()["items"]] == ["supplier_product_foreign"]

    session.query(SupplierProductModel).filter(SupplierProductModel.tenant_id == "tenant_acme").delete()
    session.commit()
    empty = client.get("/products")

    assert empty.status_code == 200
    assert empty.json()["items"] == []
    assert empty.json()["nextCursor"] is None


def test_browse_products_hides_inactive_until_customer_includes_it() -> None:
    client, session = _client()
    _seed_identity(session, tenant_id="tenant_northstar")
    _seed_import(session, "tenant_northstar")
    active = _product("supplier_product_active", tenant_id="tenant_northstar", row=1, updated_at=_NOW, title="Active Shoe")
    active.lifecycle_status = "active"
    inactive = _product("supplier_product_inactive", tenant_id="tenant_northstar", row=2, updated_at=_NOW, title="Inactive Shoe")
    inactive.lifecycle_status = "inactive"
    session.add_all([active, inactive])
    session.commit()
    _login(client, tenant_id="tenant_northstar")

    default_page = client.get("/products")
    explicit_page = client.get("/products?lifecycleStatus=active&lifecycleStatus=inactive&lifecycleStatus=unknown")

    assert [item["id"] for item in default_page.json()["items"]] == ["supplier_product_active"]
    assert {item["id"] for item in explicit_page.json()["items"]} == {
        "supplier_product_active",
        "supplier_product_inactive",
    }


def test_product_browse_rejects_invalid_cursor_unauthenticated_and_denied(monkeypatch) -> None:
    client, session = _client()
    _seed_identity(session, tenant_id="tenant_northstar")

    assert client.get("/products").status_code == 401
    _login(client, tenant_id="tenant_northstar")

    invalid_cursor = client.get("/products?cursor=not-a-cursor")
    assert invalid_cursor.status_code == 422
    assert invalid_cursor.json() == {"code": "invalid_product_cursor"}

    def deny(_self, _authenticated_session, _capability: str) -> None:
        raise AuthorizationDeniedError("denied")

    monkeypatch.setattr(RequireCapability, "execute", deny)
    denied = client.get("/products")
    assert denied.status_code == 403


def test_product_routes_declare_typed_response_schemas() -> None:
    schema = create_app().openapi()

    browse_response = schema["paths"]["/products"]["get"]["responses"]["200"]["content"]["application/json"]["schema"]
    detail_response = schema["paths"]["/products/{product_id}"]["get"]["responses"]["200"]["content"]["application/json"]["schema"]

    assert browse_response["$ref"].endswith("/ProductListResponse")
    assert detail_response["$ref"].endswith("/ProductDetailResponse")


def test_product_detail_returns_provenance_and_safe_not_found_for_unknown_or_foreign_product() -> None:
    client, session = _client()
    _seed_identity(session, tenant_id="tenant_northstar")
    _seed_identity(session, tenant_id="tenant_acme")
    _seed_import(session, "tenant_northstar")
    _seed_import(session, "tenant_acme")
    session.add_all(
        [
            _product("supplier_product_detail", tenant_id="tenant_northstar", row=7, updated_at=_NOW, title="Detail Shoe"),
            _product("supplier_product_foreign", tenant_id="tenant_acme", row=8, updated_at=_NOW, title="Foreign Shoe"),
        ]
    )
    session.commit()
    _login(client, tenant_id="tenant_northstar")

    response = client.get("/products/supplier_product_detail")

    assert response.status_code == 200
    body = response.json()
    assert body["id"] == "supplier_product_detail"
    assert body["title"] == "Detail Shoe"
    assert body["supplierSku"] == "SKU-7"
    assert body["catalogSourceId"] == "catalog_source_legacy_tenant_northstar"
    assert body["catalogSourceDisplayName"] == "Browser Upload"
    assert body["brand"] == "Northstar"
    assert body["category"] == "Footwear"
    assert body["price"] == "89.99"
    assert body["currency"] == "USD"
    assert body["gtin"] is None
    assert body["manufacturerPartNumber"] is None
    assert body["importId"] == "import_tenant_northstar"
    assert body["sourceRowNumber"] == 7
    assert body["source"] == {"importId": "import_tenant_northstar", "rowNumber": 7}
    assert body["rawSource"] == {"supplier_sku": "SKU-7", "title": "Detail Shoe"}
    assert body["provenance"] == {
        "mappingVersion": "m3_supplier_v1",
        "sourceRowNumber": 7,
        "importId": "import_tenant_northstar",
    }
    assert "tenantId" not in body

    unknown = client.get("/products/supplier_product_missing")
    foreign = client.get("/products/supplier_product_foreign")

    assert unknown.status_code == 404
    assert unknown.json() == {"code": "product_not_found"}
    assert foreign.status_code == 404
    assert foreign.json() == {"code": "product_not_found"}
