"""Search API schemas."""

from __future__ import annotations

from pydantic import BaseModel, Field


class SearchQueryResponse(BaseModel):
    submitted: str
    normalized: str


class SearchConfigurationResponse(BaseModel):
    id: str
    version: str


class SearchResultItemResponse(BaseModel):
    productId: str
    position: int = Field(ge=1)
    title: str
    supplierSku: str
    catalogSourceId: str
    catalogSourceDisplayName: str | None
    lifecycleStatus: str
    brand: str | None
    category: str | None
    price: str
    currency: str
    score: float
    matchedFields: tuple[str, ...]
    importId: str
    sourceRowNumber: int = Field(ge=1)


class SearchProductsResponse(BaseModel):
    query: SearchQueryResponse
    mode: str
    configuration: SearchConfigurationResponse
    items: tuple[SearchResultItemResponse, ...]
    nextCursor: str | None
    limit: int = Field(ge=1, le=50)


class SearchFilterOptionResponse(BaseModel):
    field: str
    displayValue: str
    normalizedKey: str


class SearchFilterOptionsResponse(BaseModel):
    field: str
    items: tuple[SearchFilterOptionResponse, ...]
