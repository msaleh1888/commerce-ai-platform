from __future__ import annotations

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import JSONResponse

from commerce_ai_api.api.dependencies.auth import get_db_session, require_capability
from commerce_ai_api.api.schemas.search import (
    SearchFilterOptionResponse,
    SearchFilterOptionsResponse,
    SearchConfigurationResponse,
    SearchProductsResponse,
    SearchQueryResponse,
    SearchResultItemResponse,
)
from commerce_ai_api.core.retrieval_wiring import build_filter_options, build_search_products
from commerce_ai_api.modules.identity.application.dtos import AuthenticatedSessionDTO
from commerce_ai_api.modules.retrieval.application.errors import InvalidSearchCursorError, InvalidSearchQueryError
from commerce_ai_api.modules.retrieval.application.use_cases import (
    SearchProducts,
    SearchProductsRequest,
    SuggestSearchFilterOptions,
    SuggestSearchFilterOptionsRequest,
)


router = APIRouter(prefix="/search", tags=["search"])


def search_products_use_case(db_session=Depends(get_db_session)) -> SearchProducts:
    return build_search_products(db_session)


def filter_options_use_case(db_session=Depends(get_db_session)) -> SuggestSearchFilterOptions:
    return build_filter_options(db_session)


@router.get("/filter-options", response_model=SearchFilterOptionsResponse)
def filter_options(
    field: str = Query(...),
    q: str | None = Query(default=None),
    limit: int = Query(default=20),
    authenticated_session: AuthenticatedSessionDTO = Depends(require_capability("catalog.product:read")),
    use_case: SuggestSearchFilterOptions = Depends(filter_options_use_case),
) -> SearchFilterOptionsResponse | JSONResponse:
    try:
        result = use_case.execute(
            SuggestSearchFilterOptionsRequest(
                tenant_id=authenticated_session.tenant_context.tenant_id,
                field=field,
                q=q,
                limit=limit,
            )
        )
    except InvalidSearchQueryError:
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content={"code": "invalid_search_filter", "message": "Search filter option request is invalid."},
        )
    return SearchFilterOptionsResponse(
        field=field,
        items=tuple(
            SearchFilterOptionResponse(
                field=item.field,
                displayValue=item.display_value,
                normalizedKey=item.normalized_key,
            )
            for item in result
        ),
    )


@router.get("/products", response_model=SearchProductsResponse)
def search_products(
    q: str = Query(...),
    brand: list[str] | None = Query(default=None),
    category: list[str] | None = Query(default=None),
    currency: str | None = Query(default=None),
    min_price: str | None = Query(default=None, alias="minPrice"),
    max_price: str | None = Query(default=None, alias="maxPrice"),
    lifecycle_status: list[str] | None = Query(default=None, alias="lifecycleStatus"),
    cursor: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=50),
    authenticated_session: AuthenticatedSessionDTO = Depends(require_capability("catalog.product:read")),
    use_case: SearchProducts = Depends(search_products_use_case),
) -> SearchProductsResponse | JSONResponse:
    try:
        result = use_case.execute(
            SearchProductsRequest(
                tenant_id=authenticated_session.tenant_context.tenant_id,
                query=q,
                cursor=cursor,
                limit=limit,
                brand=tuple(brand or ()),
                category=tuple(category or ()),
                currency=currency,
                min_price=min_price,
                max_price=max_price,
                lifecycle_statuses=tuple(lifecycle_status or ()),
            )
        )
    except InvalidSearchQueryError:
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content={"code": "invalid_search_query", "message": "Search query or filters are invalid."},
        )
    except InvalidSearchCursorError:
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content={"code": "invalid_search_cursor", "message": "Search cursor is invalid for this query."},
        )

    return SearchProductsResponse(
        query=SearchQueryResponse(submitted=result.query.submitted, normalized=result.query.normalized),
        mode=result.mode,
        configuration=SearchConfigurationResponse(id=result.configuration.id, version=result.configuration.version),
        items=tuple(
            SearchResultItemResponse(
                productId=item.product_id,
                position=item.position,
                title=item.title,
                supplierSku=item.supplier_sku,
                catalogSourceId=item.catalog_source_id,
                catalogSourceDisplayName=item.catalog_source_display_name,
                lifecycleStatus=item.lifecycle_status,
                brand=item.brand,
                category=item.category,
                price=str(item.price),
                currency=item.currency,
                score=item.score,
                matchedFields=item.matched_fields,
                importId=item.import_id,
                sourceRowNumber=item.source_row_number,
            )
            for item in result.items
        ),
        nextCursor=result.next_cursor,
        limit=result.limit,
    )
