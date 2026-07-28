from __future__ import annotations

from datetime import datetime
from typing import Protocol

from commerce_ai_api.modules.catalog.application.dtos import (
    LexicalDocumentPageDTO,
    LexicalDocumentQuery,
    ProductBrowserPageDTO,
    ProductDetailDTO,
    SearchFilterOptionDTO,
    SupplierProductPageDTO,
    UpsertSupplierProductCommand,
)


class SupplierProductWriter(Protocol):
    def upsert_from_import(self, command: UpsertSupplierProductCommand) -> None:
        ...


class SupplierProductReader(Protocol):
    def list_for_import(
        self,
        *,
        tenant_id: str,
        import_id: str,
        after_row: int | None,
        limit: int,
    ) -> SupplierProductPageDTO:
        ...


class CatalogProductReader(Protocol):
    def browse(
        self,
        *,
        tenant_id: str,
        as_of: datetime,
        last_updated_at: datetime | None,
        last_id: str | None,
        limit: int,
    ) -> ProductBrowserPageDTO:
        ...

    def get_by_id(self, *, tenant_id: str, product_id: str) -> ProductDetailDTO | None:
        ...


class CatalogLexicalDocumentReader(Protocol):
    def search(self, query: LexicalDocumentQuery) -> LexicalDocumentPageDTO:
        ...


class CatalogProductFilterOptionReader(Protocol):
    def suggest_options(
        self, *, tenant_id: str, field: str, q: str | None, limit: int
    ) -> tuple[SearchFilterOptionDTO, ...]:
        ...


class CatalogProductFilterOptionReader(Protocol):
    def suggest_options(self, *, tenant_id: str, field: str, q: str | None, limit: int) -> tuple[SearchFilterOptionDTO, ...]:
        ...
