from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from commerce_ai_api.api.dependencies.auth import get_db_session
from commerce_ai_api.api.routes.search import router as search_router, search_products_use_case
from commerce_ai_api.api.schemas.search import SearchProductsResponse
from commerce_ai_api.db.base import Base
from commerce_ai_api.main import create_app
from commerce_ai_api.modules.catalog.application.dtos import LexicalDocumentMatchDTO, LexicalDocumentPageDTO
from commerce_ai_api.modules.identity.application.errors import AuthorizationDeniedError
from commerce_ai_api.modules.identity.application.use_cases import RequireCapability
from commerce_ai_api.modules.identity.domain.entities import User
from commerce_ai_api.modules.identity.domain.passwords import hash_password
from commerce_ai_api.modules.identity.infrastructure.persistence import models as identity_models
from commerce_ai_api.modules.identity.infrastructure.persistence.repositories import UserRepository
from commerce_ai_api.modules.retrieval.application.use_cases import SearchProducts
from commerce_ai_api.modules.tenancy.domain.entities import Membership, Tenant
from commerce_ai_api.modules.tenancy.domain.roles import Role
from commerce_ai_api.modules.tenancy.infrastructure.persistence import models as tenancy_models
from commerce_ai_api.modules.tenancy.infrastructure.persistence.repositories import MembershipRepository, TenantRepository


_ = (identity_models, tenancy_models)
_NOW = datetime(2026, 7, 26, tzinfo=UTC)
_PASSWORD = "local-only-test-password"


class RecordingCatalogReader:
    def __init__(self, page: LexicalDocumentPageDTO) -> None:
        self.page = page
        self.queries = []

    def search(self, query):
        self.queries.append(query)
        return self.page


def _match(product_id: str = "supplier_product_1") -> LexicalDocumentMatchDTO:
    return LexicalDocumentMatchDTO(
        product_id=product_id,
        title="Trail Shoe",
        supplier_sku="SKU-1",
        brand="Northstar",
        category="Footwear",
        price=Decimal("89.99"),
        currency="USD",
        import_id="import_1",
        source_row_number=5,
        score=0.42,
        matched_fields=("title", "supplierSku"),
    )


def _client(reader: RecordingCatalogReader | None = None) -> tuple[TestClient, Session, RecordingCatalogReader]:
    engine = create_engine(
        "sqlite+pysqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, expire_on_commit=False)
    session = session_factory()
    app = create_app()
    catalog_reader = reader or RecordingCatalogReader(LexicalDocumentPageDTO(items=(_match(),), has_next_page=False))

    def override_db_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_db_session] = override_db_session
    app.dependency_overrides[search_products_use_case] = lambda: SearchProducts(
        catalog_reader,
        clock=lambda: _NOW,
    )
    return TestClient(app), session, catalog_reader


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
    response = client.post("/auth/login", json={"email": "nora.manager@northstar.example", "password": _PASSWORD})
    assert response.status_code == 200


def test_authorized_search_returns_lexical_results_for_active_tenant() -> None:
    client, session, reader = _client()
    _seed_identity(session)
    _login(client)

    response = client.get("/search/products?q=trail%20shoe&limit=20")

    assert response.status_code == 200
    body = response.json()
    assert body["query"] == {"submitted": "trail shoe", "normalized": "trail shoe"}
    assert body["mode"] == "lexical"
    assert body["configuration"] == {"id": "lexical_postgres_fts_v1", "version": "2026-07-26"}
    assert body["items"][0] == {
        "productId": "supplier_product_1",
        "position": 1,
        "title": "Trail Shoe",
        "supplierSku": "SKU-1",
        "brand": "Northstar",
        "category": "Footwear",
        "price": "89.99",
        "currency": "USD",
        "score": 0.42,
        "matchedFields": ["title", "supplierSku"],
        "importId": "import_1",
        "sourceRowNumber": 5,
    }
    assert set(body["items"][0]) == {
        "productId",
        "position",
        "title",
        "supplierSku",
        "brand",
        "category",
        "price",
        "currency",
        "score",
        "matchedFields",
        "importId",
        "sourceRowNumber",
    }
    assert "tenantId" not in body["items"][0]
    assert "rawSource" not in body["items"][0]
    assert "provenance" not in body["items"][0]
    assert "_sa_instance_state" not in body["items"][0]
    assert reader.queries[0].tenant_id == "tenant_northstar"
    route = next(route for route in search_router.routes if getattr(route, "path", None) == "/search/products")
    assert getattr(route, "response_model", None) is SearchProductsResponse


def test_search_returns_zero_results_without_cross_tenant_leak() -> None:
    reader = RecordingCatalogReader(LexicalDocumentPageDTO(items=(), has_next_page=False))
    client, session, _reader = _client(reader)
    _seed_identity(session)
    _login(client)

    response = client.get("/search/products?q=acme-only")

    assert response.status_code == 200
    assert response.json()["items"] == []
    assert _reader.queries[0].tenant_id == "tenant_northstar"


def test_search_rejects_blank_query_invalid_cursor_unauthenticated_and_denied(monkeypatch: pytest.MonkeyPatch) -> None:
    client, session, _reader = _client()
    _seed_identity(session)

    assert client.get("/search/products?q=trail").status_code == 401
    _login(client)

    blank = client.get("/search/products?q=%20%20")
    invalid_cursor = client.get("/search/products?q=trail&cursor=not-a-cursor")
    assert blank.status_code == 422
    assert blank.json()["code"] == "invalid_search_query"
    assert invalid_cursor.status_code == 422
    assert invalid_cursor.json()["code"] == "invalid_search_cursor"

    def deny(_self, _authenticated_session, _capability: str) -> None:
        raise AuthorizationDeniedError("denied")

    monkeypatch.setattr(RequireCapability, "execute", deny)
    denied = client.get("/search/products?q=trail")
    assert denied.status_code == 403
