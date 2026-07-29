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
from commerce_ai_api.api.routes.search import filter_options_use_case, router as search_router, search_products_use_case
from commerce_ai_api.api.schemas.search import SearchFilterOptionsResponse, SearchProductsResponse
from commerce_ai_api.db.base import Base
from commerce_ai_api.main import create_app
from commerce_ai_api.modules.catalog.application.dtos import LexicalDocumentMatchDTO, LexicalDocumentPageDTO, SearchFilterOptionDTO
from commerce_ai_api.modules.catalog_ingestion.application.dtos import CatalogSourceDisplayDTO
from commerce_ai_api.modules.identity.application.errors import AuthorizationDeniedError
from commerce_ai_api.modules.identity.application.use_cases import RequireCapability
from commerce_ai_api.modules.identity.domain.entities import User
from commerce_ai_api.modules.identity.domain.passwords import hash_password
from commerce_ai_api.modules.identity.infrastructure.persistence import models as identity_models
from commerce_ai_api.modules.identity.infrastructure.persistence.repositories import UserRepository
from commerce_ai_api.modules.retrieval.application.use_cases import SearchProducts, SuggestSearchFilterOptions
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

    def suggest_options(self, *, tenant_id, field, q, limit):
        self.queries.append({"tenant_id": tenant_id, "field": field, "q": q, "limit": limit})
        return (
            SearchFilterOptionDTO(field=field, display_value="Northstar", normalized_key="northstar"),
        )


class RecordingSourceDisplayReader:
    def __init__(self) -> None:
        self.queries = []

    def get_display_names(self, *, tenant_id: str, source_ids: tuple[str, ...]) -> dict[str, CatalogSourceDisplayDTO]:
        self.queries.append({"tenant_id": tenant_id, "source_ids": source_ids})
        if tenant_id != "tenant_northstar":
            return {}
        return {
            "catalog_source_main": CatalogSourceDisplayDTO(
                id="catalog_source_main",
                display_name="Northstar Main Feed",
            )
        }


def _match(product_id: str = "supplier_product_1") -> LexicalDocumentMatchDTO:
    return LexicalDocumentMatchDTO(
        product_id=product_id,
        title="Trail Shoe",
        supplier_sku="SKU-1",
        catalog_source_id="catalog_source_main",
        lifecycle_status="active",
        brand="Northstar",
        category="Footwear",
        price=Decimal("89.99"),
        currency="USD",
        import_id="import_1",
        source_row_number=5,
        score=0.42,
        matched_fields=("title", "supplierSku"),
    )


def _client(
    reader: RecordingCatalogReader | None = None,
    source_display_reader: RecordingSourceDisplayReader | None = None,
) -> tuple[TestClient, Session, RecordingCatalogReader, RecordingSourceDisplayReader]:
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
    display_reader = source_display_reader or RecordingSourceDisplayReader()

    def override_db_session() -> Iterator[Session]:
        yield session

    app.dependency_overrides[get_db_session] = override_db_session
    app.dependency_overrides[search_products_use_case] = lambda: SearchProducts(
        catalog_reader,
        display_reader,
        clock=lambda: _NOW,
    )
    app.dependency_overrides[filter_options_use_case] = lambda: SuggestSearchFilterOptions(catalog_reader)
    return TestClient(app), session, catalog_reader, display_reader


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
    client, session, reader, display_reader = _client()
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
        "catalogSourceId": "catalog_source_main",
        "catalogSourceDisplayName": "Northstar Main Feed",
        "lifecycleStatus": "active",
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
        "catalogSourceId",
        "catalogSourceDisplayName",
        "lifecycleStatus",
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
    assert display_reader.queries == [
        {"tenant_id": "tenant_northstar", "source_ids": ("catalog_source_main",)}
    ]
    route = next(route for route in search_router.routes if getattr(route, "path", None) == "/search/products")
    assert getattr(route, "response_model", None) is SearchProductsResponse


def test_search_products_accepts_typed_filters_and_repeated_values() -> None:
    client, session, reader, _display_reader = _client()
    _seed_identity(session)
    _login(client)

    response = client.get(
        "/search/products?q=trail&brand=Northstar&brand=Alpine&category=Footwear&currency=USD&minPrice=80.00&maxPrice=100.00"
    )

    assert response.status_code == 200
    filters = reader.queries[0].filters
    assert filters.brand_keys == ("alpine", "northstar")
    assert filters.category_keys == ("footwear",)
    assert filters.currency == "USD"
    assert filters.min_price == Decimal("80.00")
    assert filters.max_price == Decimal("100.00")


def test_search_products_accepts_explicit_lifecycle_filter_set() -> None:
    client, session, reader, _display_reader = _client()
    _seed_identity(session)
    _login(client)

    response = client.get("/search/products?q=trail&lifecycleStatus=inactive&lifecycleStatus=active")

    assert response.status_code == 200
    assert reader.queries[0].filters.lifecycle_statuses == ("active", "inactive")


def test_search_returns_zero_results_without_cross_tenant_leak() -> None:
    reader = RecordingCatalogReader(LexicalDocumentPageDTO(items=(), has_next_page=False))
    client, session, _reader, display_reader = _client(reader)
    _seed_identity(session)
    _login(client)

    response = client.get("/search/products?q=acme-only")

    assert response.status_code == 200
    assert response.json()["items"] == []
    assert _reader.queries[0].tenant_id == "tenant_northstar"
    assert display_reader.queries == [{"tenant_id": "tenant_northstar", "source_ids": ()}]


def test_search_rejects_invalid_filters_as_typed_422() -> None:
    client, session, reader, _display_reader = _client()
    _seed_identity(session)
    _login(client)

    response = client.get("/search/products?q=trail&currency=usd&minPrice=80.00")

    assert response.status_code == 422
    assert response.json() == {
        "code": "invalid_search_query",
        "message": "Search query or filters are invalid.",
    }
    assert reader.queries == []


@pytest.mark.parametrize("price", ["NaN", "sNaN", "Infinity", "-Infinity"])
def test_search_rejects_non_finite_price_filters_as_typed_422(price: str) -> None:
    client, session, reader, _display_reader = _client()
    _seed_identity(session)
    _login(client)

    response = client.get(f"/search/products?q=trail&currency=USD&minPrice={price}")

    assert response.status_code == 422
    assert response.json() == {
        "code": "invalid_search_query",
        "message": "Search query or filters are invalid.",
    }
    assert reader.queries == []


def test_search_rejects_blank_query_invalid_cursor_unauthenticated_and_denied(monkeypatch: pytest.MonkeyPatch) -> None:
    client, session, _reader, _display_reader = _client()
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


def test_filter_options_return_tenant_scoped_safe_payload_and_route_model() -> None:
    client, session, reader, _display_reader = _client()
    _seed_identity(session)
    _login(client)

    response = client.get("/search/filter-options?field=brand&q=Nor&limit=20")

    assert response.status_code == 200
    assert response.json() == {
        "field": "brand",
        "items": [{"field": "brand", "displayValue": "Northstar", "normalizedKey": "northstar"}],
    }
    assert reader.queries[-1] == {"tenant_id": "tenant_northstar", "field": "brand", "q": "nor", "limit": 20}
    assert set(response.json()["items"][0]) == {"field", "displayValue", "normalizedKey"}
    route = next(route for route in search_router.routes if getattr(route, "path", None) == "/search/filter-options")
    assert getattr(route, "response_model", None) is SearchFilterOptionsResponse


def test_filter_options_reject_invalid_input_unauthenticated_and_denied(monkeypatch: pytest.MonkeyPatch) -> None:
    client, session, _reader, _display_reader = _client()
    _seed_identity(session)

    assert client.get("/search/filter-options?field=brand").status_code == 401
    _login(client)

    invalid_field = client.get("/search/filter-options?field=status")
    invalid_limit = client.get("/search/filter-options?field=brand&limit=21")
    assert invalid_field.status_code == 422
    assert invalid_field.json()["code"] == "invalid_search_filter"
    assert invalid_limit.status_code == 422

    def deny(_self, _authenticated_session, _capability: str) -> None:
        raise AuthorizationDeniedError("denied")

    monkeypatch.setattr(RequireCapability, "execute", deny)
    denied = client.get("/search/filter-options?field=brand")
    assert denied.status_code == 403
