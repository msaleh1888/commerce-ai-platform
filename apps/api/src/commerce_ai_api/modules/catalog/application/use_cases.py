from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import UTC, datetime

from commerce_ai_api.modules.audit.application.contracts import SupplierProductLifecycleAuditWriter
from commerce_ai_api.modules.audit.application.dtos import RecordSupplierProductLifecycleEventCommand
from commerce_ai_api.modules.catalog.application.contracts import CatalogProductReader, SupplierProductWriter
from commerce_ai_api.modules.catalog.application.cursors import (
    ProductBrowserCursor,
    decode_product_browser_cursor,
    encode_product_browser_cursor,
)
from commerce_ai_api.modules.catalog.application.dtos import ProductBrowserItemDTO
from commerce_ai_api.modules.catalog.application.dtos import ProductDetailDTO
from commerce_ai_api.modules.catalog.application.dtos import UpsertSupplierProductCommand, UpsertSupplierProductResultDTO
from commerce_ai_api.modules.catalog_ingestion.application.contracts import CatalogSourceDisplayReader

_DEFAULT_LIFECYCLE_STATUSES = ("active", "unknown")
_VALID_LIFECYCLE_STATUSES = frozenset({"active", "inactive", "unknown"})


@dataclass(frozen=True)
class BrowseSupplierProductsResult:
    items: tuple[ProductBrowserItemDTO, ...]
    next_cursor: str | None
    limit: int


class BrowseSupplierProducts:
    def __init__(
        self,
        products: CatalogProductReader,
        source_display_reader: CatalogSourceDisplayReader | None = None,
        *,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._products = products
        self._source_display_reader = source_display_reader or _NoSourceDisplayReader()
        self._clock = clock or (lambda: datetime.now(UTC))

    def execute(
        self,
        *,
        tenant_id: str,
        cursor: str | None,
        limit: int,
        lifecycle_statuses: tuple[str, ...] = _DEFAULT_LIFECYCLE_STATUSES,
    ) -> BrowseSupplierProductsResult:
        lifecycle_statuses = _canonicalize_lifecycle_statuses(lifecycle_statuses)
        decoded_cursor = decode_product_browser_cursor(cursor) if cursor else None
        if decoded_cursor is not None and decoded_cursor.lifecycle_statuses != lifecycle_statuses:
            raise InvalidProductCursorError("Product cursor lifecycle filter does not match this query.")
        as_of = decoded_cursor.as_of if decoded_cursor else self._clock()
        page = self._products.browse(
            tenant_id=tenant_id,
            as_of=as_of,
            last_updated_at=decoded_cursor.last_updated_at if decoded_cursor else None,
            last_id=decoded_cursor.last_id if decoded_cursor else None,
            lifecycle_statuses=lifecycle_statuses,
            limit=limit,
        )
        next_cursor = None
        if page.has_next_page and page.items:
            last_item = page.items[-1]
            next_cursor = encode_product_browser_cursor(
                ProductBrowserCursor(
                    as_of=as_of,
                    last_updated_at=last_item.updated_at,
                    last_id=last_item.id,
                    lifecycle_statuses=lifecycle_statuses,
                )
            )
        return BrowseSupplierProductsResult(
            items=_enrich_browser_items(
                tenant_id=tenant_id,
                items=page.items,
                source_display_reader=self._source_display_reader,
            ),
            next_cursor=next_cursor,
            limit=limit,
        )


class GetSupplierProduct:
    def __init__(self, products: CatalogProductReader, source_display_reader: CatalogSourceDisplayReader | None = None) -> None:
        self._products = products
        self._source_display_reader = source_display_reader or _NoSourceDisplayReader()

    def execute(self, *, tenant_id: str, product_id: str) -> ProductDetailDTO | None:
        if not product_id or len(product_id) > 64:
            return None
        product = self._products.get_by_id(tenant_id=tenant_id, product_id=product_id)
        if product is None:
            return None
        source = self._source_display_reader.get_display_names(
            tenant_id=tenant_id,
            source_ids=(product.catalog_source_id,),
        ).get(product.catalog_source_id)
        return replace(product, catalog_source_display_name=source.display_name if source is not None else None)


class UpsertSupplierProductFromImport:
    def __init__(self, writer: SupplierProductWriter, audit: SupplierProductLifecycleAuditWriter) -> None:
        self._writer = writer
        self._audit = audit

    def execute(self, command: UpsertSupplierProductCommand) -> UpsertSupplierProductResultDTO:
        result = self._writer.upsert_from_import(command)
        if result.lifecycle_transition is not None:
            transition = result.lifecycle_transition
            self._audit.record_supplier_product_lifecycle_change(
                RecordSupplierProductLifecycleEventCommand(
                    tenant_id=transition.tenant_id,
                    supplier_product_id=transition.supplier_product_id,
                    catalog_source_id=transition.catalog_source_id,
                    prior_status=transition.prior_status,
                    new_status=transition.new_status,
                    import_id=transition.import_id,
                    source_row_number=transition.source_row_number,
                    operation_id=transition.operation_id,
                    correlation_id=transition.correlation_id,
                )
            )
        return result


def _canonicalize_lifecycle_statuses(values: tuple[str, ...]) -> tuple[str, ...]:
    if not values:
        values = _DEFAULT_LIFECYCLE_STATUSES
    canonical = tuple(sorted(set(value.strip().casefold() for value in values)))
    if any(value not in _VALID_LIFECYCLE_STATUSES for value in canonical):
        raise InvalidProductCursorError("Lifecycle status filter is invalid.")
    return canonical


def _enrich_browser_items(
    *,
    tenant_id: str,
    items: tuple[ProductBrowserItemDTO, ...],
    source_display_reader: CatalogSourceDisplayReader,
) -> tuple[ProductBrowserItemDTO, ...]:
    source_ids = tuple(sorted({item.catalog_source_id for item in items}))
    source_names = source_display_reader.get_display_names(tenant_id=tenant_id, source_ids=source_ids)
    return tuple(
        replace(
            item,
            catalog_source_display_name=(
                source_names[item.catalog_source_id].display_name if item.catalog_source_id in source_names else None
            ),
        )
        for item in items
    )


class _NoSourceDisplayReader:
    def get_display_names(self, *, tenant_id: str, source_ids: tuple[str, ...]):
        return {}
