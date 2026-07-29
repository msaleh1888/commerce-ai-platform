from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from commerce_ai_api.modules.catalog.application.contracts import CatalogProductReader
from commerce_ai_api.modules.catalog.application.cursors import (
    ProductBrowserCursor,
    decode_product_browser_cursor,
    encode_product_browser_cursor,
)
from commerce_ai_api.modules.catalog.application.dtos import ProductBrowserItemDTO
from commerce_ai_api.modules.catalog.application.dtos import ProductDetailDTO


@dataclass(frozen=True)
class BrowseSupplierProductsResult:
    items: tuple[ProductBrowserItemDTO, ...]
    next_cursor: str | None
    limit: int


class BrowseSupplierProducts:
    def __init__(self, products: CatalogProductReader, *, clock: Callable[[], datetime] | None = None) -> None:
        self._products = products
        self._clock = clock or (lambda: datetime.now(UTC))

    def execute(self, *, tenant_id: str, cursor: str | None, limit: int) -> BrowseSupplierProductsResult:
        decoded_cursor = decode_product_browser_cursor(cursor) if cursor else None
        as_of = decoded_cursor.as_of if decoded_cursor else self._clock()
        page = self._products.browse(
            tenant_id=tenant_id,
            as_of=as_of,
            last_updated_at=decoded_cursor.last_updated_at if decoded_cursor else None,
            last_id=decoded_cursor.last_id if decoded_cursor else None,
            limit=limit,
        )
        next_cursor = None
        if page.has_next_page and page.items:
            last_item = page.items[-1]
            next_cursor = encode_product_browser_cursor(
                ProductBrowserCursor(as_of=as_of, last_updated_at=last_item.updated_at, last_id=last_item.id)
            )
        return BrowseSupplierProductsResult(items=page.items, next_cursor=next_cursor, limit=limit)


class GetSupplierProduct:
    def __init__(self, products: CatalogProductReader) -> None:
        self._products = products

    def execute(self, *, tenant_id: str, product_id: str) -> ProductDetailDTO | None:
        if not product_id or len(product_id) > 64:
            return None
        return self._products.get_by_id(tenant_id=tenant_id, product_id=product_id)
