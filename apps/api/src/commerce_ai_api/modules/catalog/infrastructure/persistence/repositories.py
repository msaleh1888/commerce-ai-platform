from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from commerce_ai_api.modules.catalog.application.dtos import (
    ProductBrowserItemDTO,
    ProductBrowserPageDTO,
    ProductDetailDTO,
    SupplierProductPageDTO,
    SupplierProductViewDTO,
    UpsertSupplierProductCommand,
)
from commerce_ai_api.modules.catalog.infrastructure.persistence.models import SupplierProductModel


class SupplierProductRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def upsert_from_import(self, command: UpsertSupplierProductCommand) -> None:
        existing = self._session.scalar(
            select(SupplierProductModel).where(
                SupplierProductModel.tenant_id == command.tenant_id,
                SupplierProductModel.import_id == command.import_id,
                SupplierProductModel.source_row_number == command.source_row_number,
            )
        )
        now = datetime.now(UTC)
        if existing is None:
            self._session.add(
                SupplierProductModel(
                    id=f"supplier_product_{uuid4().hex}",
                    tenant_id=command.tenant_id,
                    import_id=command.import_id,
                    source_row_number=command.source_row_number,
                    supplier_sku=command.supplier_sku,
                    title=command.title,
                    brand=command.brand,
                    category=command.category,
                    price=command.price,
                    currency=command.currency,
                    gtin=command.gtin,
                    manufacturer_part_number=command.manufacturer_part_number,
                    raw_source=command.raw_source,
                    provenance=command.provenance,
                    created_at=now,
                    updated_at=now,
                )
            )
            return

        existing.supplier_sku = command.supplier_sku
        existing.title = command.title
        existing.brand = command.brand
        existing.category = command.category
        existing.price = command.price
        existing.currency = command.currency
        existing.gtin = command.gtin
        existing.manufacturer_part_number = command.manufacturer_part_number
        existing.raw_source = command.raw_source
        existing.provenance = command.provenance
        existing.updated_at = now

    def list_for_import(
        self,
        *,
        tenant_id: str,
        import_id: str,
        after_row: int | None,
        limit: int,
    ) -> SupplierProductPageDTO:
        statement = select(SupplierProductModel).where(
            SupplierProductModel.tenant_id == tenant_id,
            SupplierProductModel.import_id == import_id,
        )
        if after_row is not None:
            statement = statement.where(SupplierProductModel.source_row_number > after_row)
        products = self._session.scalars(
            statement
            .order_by(SupplierProductModel.source_row_number)
            .limit(limit + 1)
        ).all()
        has_next_page = len(products) > limit
        page_products = products[:limit]
        items = tuple(
            SupplierProductViewDTO(
                id=product.id,
                tenant_id=product.tenant_id,
                import_id=product.import_id,
                source_row_number=product.source_row_number,
                supplier_sku=product.supplier_sku,
                title=product.title,
                brand=product.brand,
                category=product.category,
                price=str(product.price),
                currency=product.currency,
                gtin=product.gtin,
                manufacturer_part_number=product.manufacturer_part_number,
                raw_source=product.raw_source,
                provenance=product.provenance,
            )
            for product in page_products
        )
        return SupplierProductPageDTO(
            items=items,
            next_after_row=page_products[-1].source_row_number if has_next_page else None,
            limit=limit,
        )

    def browse(
        self,
        *,
        tenant_id: str,
        as_of: datetime,
        last_updated_at: datetime | None,
        last_id: str | None,
        limit: int,
    ) -> ProductBrowserPageDTO:
        statement = select(SupplierProductModel).where(
            SupplierProductModel.tenant_id == tenant_id,
            SupplierProductModel.updated_at <= as_of,
        )
        if last_updated_at is not None and last_id is not None:
            statement = statement.where(
                (SupplierProductModel.updated_at < last_updated_at)
                | ((SupplierProductModel.updated_at == last_updated_at) & (SupplierProductModel.id < last_id))
            )
        products = self._session.scalars(
            statement.order_by(SupplierProductModel.updated_at.desc(), SupplierProductModel.id.desc()).limit(limit + 1)
        ).all()
        page_products = products[:limit]
        return ProductBrowserPageDTO(
            items=tuple(_to_browser_item(product) for product in page_products),
            has_next_page=len(products) > limit,
            limit=limit,
        )

    def get_by_id(self, *, tenant_id: str, product_id: str) -> ProductDetailDTO | None:
        product = self._session.scalar(
            select(SupplierProductModel).where(
                SupplierProductModel.tenant_id == tenant_id,
                SupplierProductModel.id == product_id,
            )
        )
        if product is None:
            return None
        return ProductDetailDTO(
            id=product.id,
            title=product.title,
            supplier_sku=product.supplier_sku,
            brand=product.brand,
            category=product.category,
            price=product.price,
            currency=product.currency,
            gtin=product.gtin,
            manufacturer_part_number=product.manufacturer_part_number,
            import_id=product.import_id,
            source_row_number=product.source_row_number,
            raw_source=product.raw_source,
            provenance=product.provenance,
            created_at=product.created_at,
            updated_at=product.updated_at,
        )


def _to_browser_item(product: SupplierProductModel) -> ProductBrowserItemDTO:
    return ProductBrowserItemDTO(
        id=product.id,
        title=product.title,
        supplier_sku=product.supplier_sku,
        brand=product.brand,
        category=product.category,
        price=product.price,
        currency=product.currency,
        import_id=product.import_id,
        source_row_number=product.source_row_number,
        updated_at=product.updated_at,
    )
