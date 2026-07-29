from __future__ import annotations

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import JSONResponse

from commerce_ai_api.api.dependencies.auth import get_db_session, require_capability
from commerce_ai_api.api.schemas.products import (
    ProductDetailResponse,
    ProductListItemResponse,
    ProductListResponse,
    ProductSourceReferenceResponse,
    serialize_datetime,
    serialize_decimal,
)
from commerce_ai_api.core.catalog_wiring import build_browse_supplier_products, build_get_supplier_product
from commerce_ai_api.modules.catalog.application.errors import InvalidProductCursorError
from commerce_ai_api.modules.catalog.application.use_cases import BrowseSupplierProducts, GetSupplierProduct
from commerce_ai_api.modules.identity.application.dtos import AuthenticatedSessionDTO


router = APIRouter(prefix="/products", tags=["products"])


def browse_supplier_products_use_case(db_session=Depends(get_db_session)) -> BrowseSupplierProducts:
    return build_browse_supplier_products(db_session)


def get_supplier_product_use_case(db_session=Depends(get_db_session)) -> GetSupplierProduct:
    return build_get_supplier_product(db_session)


@router.get("", response_model=ProductListResponse)
def browse_supplier_products(
    cursor: str | None = Query(default=None),
    lifecycle_status: list[str] | None = Query(default=None, alias="lifecycleStatus"),
    limit: int = Query(default=50, ge=1, le=100),
    authenticated_session: AuthenticatedSessionDTO = Depends(require_capability("catalog.product:read")),
    use_case: BrowseSupplierProducts = Depends(browse_supplier_products_use_case),
) -> ProductListResponse | JSONResponse:
    try:
        result = use_case.execute(
            tenant_id=authenticated_session.tenant_context.tenant_id,
            cursor=cursor,
            lifecycle_statuses=tuple(lifecycle_status or ()),
            limit=limit,
        )
    except InvalidProductCursorError:
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content={"code": "invalid_product_cursor"},
        )

    return ProductListResponse(
        items=tuple(
            ProductListItemResponse(
                id=item.id,
                title=item.title,
                supplierSku=item.supplier_sku,
                catalogSourceId=item.catalog_source_id,
                catalogSourceDisplayName=item.catalog_source_display_name,
                lifecycleStatus=item.lifecycle_status,
                brand=item.brand,
                category=item.category,
                price=serialize_decimal(item.price),
                currency=item.currency,
                importId=item.import_id,
                sourceRowNumber=item.source_row_number,
                updatedAt=serialize_datetime(item.updated_at),
            )
            for item in result.items
        ),
        nextCursor=result.next_cursor,
        limit=result.limit,
    )


@router.get("/{product_id}", response_model=ProductDetailResponse)
def get_supplier_product(
    product_id: str,
    authenticated_session: AuthenticatedSessionDTO = Depends(require_capability("catalog.product:read")),
    use_case: GetSupplierProduct = Depends(get_supplier_product_use_case),
) -> ProductDetailResponse | JSONResponse:
    product = use_case.execute(
        tenant_id=authenticated_session.tenant_context.tenant_id,
        product_id=product_id,
    )
    if product is None:
        return JSONResponse(status_code=status.HTTP_404_NOT_FOUND, content={"code": "product_not_found"})
    return ProductDetailResponse(
        id=product.id,
        title=product.title,
        supplierSku=product.supplier_sku,
        catalogSourceId=product.catalog_source_id,
        catalogSourceDisplayName=product.catalog_source_display_name,
        lifecycleStatus=product.lifecycle_status,
        brand=product.brand,
        category=product.category,
        price=serialize_decimal(product.price),
        currency=product.currency,
        gtin=product.gtin,
        manufacturerPartNumber=product.manufacturer_part_number,
        importId=product.import_id,
        sourceRowNumber=product.source_row_number,
        rawSource=product.raw_source,
        provenance=product.provenance,
        source=ProductSourceReferenceResponse(importId=product.import_id, rowNumber=product.source_row_number),
        createdAt=serialize_datetime(product.created_at),
        updatedAt=serialize_datetime(product.updated_at),
    )
