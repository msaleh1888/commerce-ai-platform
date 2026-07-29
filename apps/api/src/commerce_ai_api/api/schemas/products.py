from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel


def serialize_decimal(value: Decimal) -> str:
    return str(value)


def serialize_datetime(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


class ProductListItemResponse(BaseModel):
    id: str
    title: str
    supplierSku: str
    catalogSourceId: str
    catalogSourceDisplayName: str | None
    lifecycleStatus: str
    brand: str | None
    category: str | None
    price: str
    currency: str
    importId: str
    sourceRowNumber: int
    updatedAt: str


class ProductListResponse(BaseModel):
    items: tuple[ProductListItemResponse, ...]
    nextCursor: str | None
    limit: int


class ProductSourceReferenceResponse(BaseModel):
    importId: str
    rowNumber: int


class ProductDetailResponse(ProductListItemResponse):
    gtin: str | None
    manufacturerPartNumber: str | None
    rawSource: dict[str, Any]
    provenance: dict[str, Any]
    source: ProductSourceReferenceResponse
    createdAt: str
