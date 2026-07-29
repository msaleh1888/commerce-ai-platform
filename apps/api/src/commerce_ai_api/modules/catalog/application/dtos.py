from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal


@dataclass(frozen=True)
class SupplierProductFilterDTO:
    brand_keys: tuple[str, ...] = ()
    category_keys: tuple[str, ...] = ()
    currency: str | None = None
    min_price: Decimal | None = None
    max_price: Decimal | None = None


@dataclass(frozen=True)
class UpsertSupplierProductCommand:
    tenant_id: str
    import_id: str
    source_row_number: int
    supplier_sku: str
    title: str
    brand: str | None
    category: str | None
    price: Decimal
    currency: str
    gtin: str | None
    manufacturer_part_number: str | None
    raw_source: dict[str, str]
    provenance: dict[str, str | int]


@dataclass(frozen=True)
class SupplierProductViewDTO:
    id: str
    tenant_id: str
    import_id: str
    source_row_number: int
    supplier_sku: str
    title: str
    brand: str | None
    category: str | None
    price: str
    currency: str
    gtin: str | None
    manufacturer_part_number: str | None
    raw_source: dict[str, str]
    provenance: dict[str, str | int]


@dataclass(frozen=True)
class SupplierProductPageDTO:
    items: tuple[SupplierProductViewDTO, ...]
    next_after_row: int | None
    limit: int


@dataclass(frozen=True)
class ProductBrowserItemDTO:
    id: str
    title: str
    supplier_sku: str
    brand: str | None
    category: str | None
    price: Decimal
    currency: str
    import_id: str
    source_row_number: int
    updated_at: datetime


@dataclass(frozen=True)
class ProductBrowserPageDTO:
    items: tuple[ProductBrowserItemDTO, ...]
    has_next_page: bool
    limit: int


@dataclass(frozen=True)
class ProductDetailDTO:
    id: str
    title: str
    supplier_sku: str
    brand: str | None
    category: str | None
    price: Decimal
    currency: str
    gtin: str | None
    manufacturer_part_number: str | None
    import_id: str
    source_row_number: int
    raw_source: dict[str, str]
    provenance: dict[str, str | int]
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class SearchFilterOptionDTO:
    field: str
    display_value: str
    normalized_key: str


@dataclass(frozen=True)
class LexicalDocumentQuery:
    tenant_id: str
    normalized_query: str
    as_of: datetime
    cursor_rank: float | None
    cursor_product_id: str | None
    limit: int
    filters: SupplierProductFilterDTO = SupplierProductFilterDTO()


@dataclass(frozen=True)
class LexicalDocumentMatchDTO:
    product_id: str
    title: str
    supplier_sku: str
    brand: str | None
    category: str | None
    price: Decimal
    currency: str
    import_id: str
    source_row_number: int
    score: float
    matched_fields: tuple[str, ...]


@dataclass(frozen=True)
class LexicalDocumentPageDTO:
    items: tuple[LexicalDocumentMatchDTO, ...]
    has_next_page: bool
