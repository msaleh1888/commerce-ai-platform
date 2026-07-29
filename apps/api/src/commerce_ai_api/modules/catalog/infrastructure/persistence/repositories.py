from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import NamedTuple
from uuid import uuid4

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from commerce_ai_api.modules.catalog.application.dtos import (
    LexicalDocumentMatchDTO,
    LexicalDocumentPageDTO,
    LexicalDocumentQuery,
    ProductBrowserItemDTO,
    ProductBrowserPageDTO,
    ProductDetailDTO,
    SearchFilterOptionDTO,
    SupplierProductPageDTO,
    SupplierProductViewDTO,
    SupplierProductLifecycleTransitionDTO,
    UpsertSupplierProductCommand,
    UpsertSupplierProductResultDTO,
)
from commerce_ai_api.modules.catalog.infrastructure.persistence.models import SupplierProductModel, SupplierProductObservationModel


class _FilterOptionSqlSpec(NamedTuple):
    column: str
    normalized_expression: str
    display_expression: str


_FILTER_OPTION_SQL_SPECS = {
    "brand": _FilterOptionSqlSpec(
        column="brand",
        normalized_expression="lower(regexp_replace(btrim(brand), '\\s+', ' ', 'g'))",
        display_expression="regexp_replace(btrim(brand), '\\s+', ' ', 'g')",
    ),
    "category": _FilterOptionSqlSpec(
        column="category",
        normalized_expression="lower(regexp_replace(btrim(category), '\\s+', ' ', 'g'))",
        display_expression="regexp_replace(btrim(category), '\\s+', ' ', 'g')",
    ),
    "currency": _FilterOptionSqlSpec(
        column="currency",
        normalized_expression="upper(btrim(currency))",
        display_expression="upper(btrim(currency))",
    ),
}
_WHITESPACE_PATTERN = re.compile(r"\s+")


def _normalize_supplier_sku(supplier_sku: str) -> str:
    normalized = _WHITESPACE_PATTERN.sub(" ", supplier_sku.strip()).casefold()
    if not normalized:
        raise ValueError("Supplier SKU is required.")
    return normalized


class SupplierProductRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def upsert_from_import(self, command: UpsertSupplierProductCommand) -> UpsertSupplierProductResultDTO:
        normalized_supplier_sku = _normalize_supplier_sku(command.supplier_sku)
        observation = self._session.scalar(
            select(SupplierProductObservationModel).where(
                SupplierProductObservationModel.tenant_id == command.tenant_id,
                SupplierProductObservationModel.import_id == command.import_id,
                SupplierProductObservationModel.source_row_number == command.source_row_number,
            )
        )
        if observation is not None:
            return UpsertSupplierProductResultDTO(
                supplier_product_id=observation.supplier_product_id,
                lifecycle_transition=None,
            )
        existing = self._session.scalar(
            select(SupplierProductModel).where(
                SupplierProductModel.tenant_id == command.tenant_id,
                SupplierProductModel.catalog_source_id == command.catalog_source_id,
                SupplierProductModel.normalized_supplier_sku == normalized_supplier_sku,
            )
        )
        now = datetime.now(UTC)
        prior_status = existing.lifecycle_status if existing is not None else None
        if existing is None:
            existing = SupplierProductModel(
                id=f"supplier_product_{uuid4().hex}",
                tenant_id=command.tenant_id,
                catalog_source_id=command.catalog_source_id,
                normalized_supplier_sku=normalized_supplier_sku,
                lifecycle_status=command.lifecycle_status,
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
            self._session.add(existing)
            self._session.flush()
        else:
            existing.import_id = command.import_id
            existing.source_row_number = command.source_row_number
            existing.supplier_sku = command.supplier_sku
            existing.title = command.title
            existing.brand = command.brand
            existing.category = command.category
            existing.price = command.price
            existing.currency = command.currency
            existing.gtin = command.gtin
            existing.manufacturer_part_number = command.manufacturer_part_number
            existing.lifecycle_status = command.lifecycle_status
            existing.raw_source = command.raw_source
            existing.provenance = command.provenance
            existing.updated_at = now

        self._session.add(
            SupplierProductObservationModel(
                id=f"supplier_product_observation_{uuid4().hex}",
                tenant_id=command.tenant_id,
                supplier_product_id=existing.id,
                catalog_source_id=command.catalog_source_id,
                import_id=command.import_id,
                source_row_number=command.source_row_number,
                supplier_sku=command.supplier_sku,
                normalized_supplier_sku=normalized_supplier_sku,
                title=command.title,
                brand=command.brand,
                category=command.category,
                price=command.price,
                currency=command.currency,
                gtin=command.gtin,
                manufacturer_part_number=command.manufacturer_part_number,
                lifecycle_status=command.lifecycle_status,
                raw_source=command.raw_source,
                provenance=command.provenance,
                observed_at=now,
            )
        )
        transition = None
        if prior_status != command.lifecycle_status:
            transition = SupplierProductLifecycleTransitionDTO(
                tenant_id=command.tenant_id,
                supplier_product_id=existing.id,
                catalog_source_id=command.catalog_source_id,
                import_id=command.import_id,
                source_row_number=command.source_row_number,
                prior_status=prior_status,
                new_status=command.lifecycle_status,
                operation_id=command.operation_id,
                correlation_id=command.correlation_id,
            )
        return UpsertSupplierProductResultDTO(supplier_product_id=existing.id, lifecycle_transition=transition)

    def list_for_import(self, *, tenant_id: str, import_id: str, after_row: int | None, limit: int) -> SupplierProductPageDTO:
        statement = select(SupplierProductModel).where(SupplierProductModel.tenant_id == tenant_id, SupplierProductModel.import_id == import_id)
        if after_row is not None:
            statement = statement.where(SupplierProductModel.source_row_number > after_row)
        products = self._session.scalars(statement.order_by(SupplierProductModel.source_row_number).limit(limit + 1)).all()
        page_products = products[:limit]
        return SupplierProductPageDTO(
            items=tuple(
                SupplierProductViewDTO(
                    id=product.id,
                    tenant_id=product.tenant_id,
                    import_id=product.import_id,
                    source_row_number=product.source_row_number,
                    supplier_sku=product.supplier_sku,
                    catalog_source_id=product.catalog_source_id,
                    catalog_source_display_name=None,
                    lifecycle_status=product.lifecycle_status,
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
            ),
            next_after_row=page_products[-1].source_row_number if len(products) > limit else None,
            limit=limit,
        )

    def browse(
        self,
        *,
        tenant_id: str,
        as_of: datetime,
        last_updated_at: datetime | None,
        last_id: str | None,
        lifecycle_statuses: tuple[str, ...],
        limit: int,
    ) -> ProductBrowserPageDTO:
        statement = select(SupplierProductModel).where(
            SupplierProductModel.tenant_id == tenant_id,
            SupplierProductModel.lifecycle_status.in_(lifecycle_statuses),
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
            catalog_source_id=product.catalog_source_id,
            catalog_source_display_name=None,
            lifecycle_status=product.lifecycle_status,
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

    def suggest_options(self, *, tenant_id: str, field: str, q: str | None, limit: int) -> tuple[SearchFilterOptionDTO, ...]:
        spec = _FILTER_OPTION_SQL_SPECS.get(field)
        if spec is None:
            raise ValueError("Unsupported supplier product filter field.")
        prefix_predicate = ""
        parameters = {"tenant_id": tenant_id, "limit": limit}
        if q is not None and q != "":
            prefix_predicate = "AND normalized_key LIKE :prefix"
            prefix = _WHITESPACE_PATTERN.sub(" ", q.strip())
            prefix = prefix.upper() if field == "currency" else prefix.lower()
            parameters["prefix"] = f"{prefix}%"
        result = self._session.execute(
            text(
                f"""
                WITH options AS (
                    SELECT {spec.display_expression} AS display_value,
                           {spec.normalized_expression} AS normalized_key
                    FROM supplier_products
                    WHERE tenant_id = :tenant_id
                      AND {spec.column} IS NOT NULL
                      AND btrim({spec.column}) <> ''
                )
                SELECT min(display_value COLLATE "C") AS display_value, normalized_key
                FROM options
                WHERE normalized_key <> ''
                  {prefix_predicate}
                GROUP BY normalized_key
                ORDER BY normalized_key ASC
                LIMIT :limit
                """
            ),
            parameters,
        )
        return tuple(
            SearchFilterOptionDTO(field=field, display_value=row["display_value"], normalized_key=row["normalized_key"])
            for row in result.mappings().all()
        )

    def search(self, query: LexicalDocumentQuery) -> LexicalDocumentPageDTO:
        result = self._session.execute(
            text(
                """
                WITH lexical_query AS (SELECT plainto_tsquery('simple', :normalized_query) AS tsq),
                ranked AS (
                    SELECT p.id AS product_id, p.title, p.supplier_sku, p.catalog_source_id, p.lifecycle_status,
                           p.brand, p.category, p.price, p.currency,
                           p.import_id, p.source_row_number,
                           ts_rank_cd((
                               setweight(to_tsvector('simple', coalesce(p.title, '')), 'A') ||
                               setweight(to_tsvector('simple', coalesce(p.supplier_sku, '')), 'A') ||
                               setweight(to_tsvector('simple', coalesce(p.gtin, '')), 'A') ||
                               setweight(to_tsvector('simple', coalesce(p.manufacturer_part_number, '')), 'A') ||
                               setweight(to_tsvector('simple', coalesce(p.brand, '')), 'B') ||
                               setweight(to_tsvector('simple', coalesce(p.category, '')), 'C')
                           ), q.tsq) AS score,
                           to_tsvector('simple', coalesce(p.title, '')) @@ q.tsq AS matched_title,
                           to_tsvector('simple', coalesce(p.supplier_sku, '')) @@ q.tsq AS matched_supplier_sku,
                           to_tsvector('simple', coalesce(p.gtin, '')) @@ q.tsq AS matched_gtin,
                           to_tsvector('simple', coalesce(p.manufacturer_part_number, '')) @@ q.tsq AS matched_mpn,
                           to_tsvector('simple', coalesce(p.brand, '')) @@ q.tsq AS matched_brand,
                           to_tsvector('simple', coalesce(p.category, '')) @@ q.tsq AS matched_category
                    FROM supplier_products p
                    CROSS JOIN lexical_query q
                    WHERE p.tenant_id = :tenant_id
                      AND p.updated_at <= :as_of
                      AND p.lifecycle_status = ANY(:lifecycle_statuses)
                      AND (
                          CAST(:has_brand_filter AS boolean) IS false
                          OR lower(regexp_replace(btrim(p.brand), '\\s+', ' ', 'g')) = ANY(:brand_keys)
                      )
                      AND (
                          CAST(:has_category_filter AS boolean) IS false
                          OR lower(regexp_replace(btrim(p.category), '\\s+', ' ', 'g')) = ANY(:category_keys)
                      )
                      AND (CAST(:currency AS varchar) IS NULL OR p.currency = CAST(:currency AS varchar))
                      AND (CAST(:min_price AS numeric) IS NULL OR p.price >= CAST(:min_price AS numeric))
                      AND (CAST(:max_price AS numeric) IS NULL OR p.price <= CAST(:max_price AS numeric))
                      AND (
                          setweight(to_tsvector('simple', coalesce(p.title, '')), 'A') ||
                          setweight(to_tsvector('simple', coalesce(p.supplier_sku, '')), 'A') ||
                          setweight(to_tsvector('simple', coalesce(p.gtin, '')), 'A') ||
                          setweight(to_tsvector('simple', coalesce(p.manufacturer_part_number, '')), 'A') ||
                          setweight(to_tsvector('simple', coalesce(p.brand, '')), 'B') ||
                          setweight(to_tsvector('simple', coalesce(p.category, '')), 'C')
                      ) @@ q.tsq
                )
                SELECT * FROM ranked
                WHERE CAST(:cursor_rank AS real) IS NULL
                   OR score < CAST(:cursor_rank AS real)
                   OR (score = CAST(:cursor_rank AS real) AND product_id > CAST(:cursor_product_id AS varchar))
                ORDER BY score DESC, product_id ASC
                LIMIT :limit_plus_one
                """
            ),
            {
                "tenant_id": query.tenant_id,
                "normalized_query": query.normalized_query,
                "as_of": query.as_of,
                "has_brand_filter": len(query.filters.brand_keys) > 0,
                "brand_keys": list(query.filters.brand_keys),
                "has_category_filter": len(query.filters.category_keys) > 0,
                "category_keys": list(query.filters.category_keys),
                "currency": query.filters.currency,
                "min_price": query.filters.min_price,
                "max_price": query.filters.max_price,
                "lifecycle_statuses": list(query.filters.lifecycle_statuses),
                "cursor_rank": query.cursor_rank,
                "cursor_product_id": query.cursor_product_id,
                "limit_plus_one": query.limit + 1,
            },
        )
        rows = result.mappings().all()
        return LexicalDocumentPageDTO(
            items=tuple(_to_lexical_match(row) for row in rows[: query.limit]),
            has_next_page=len(rows) > query.limit,
        )


def _to_lexical_match(row) -> LexicalDocumentMatchDTO:
    matched_fields = []
    for key, label in (
        ("matched_title", "title"),
        ("matched_supplier_sku", "supplierSku"),
        ("matched_gtin", "gtin"),
        ("matched_mpn", "manufacturerPartNumber"),
        ("matched_brand", "brand"),
        ("matched_category", "category"),
    ):
        if row[key]:
            matched_fields.append(label)
    return LexicalDocumentMatchDTO(
        product_id=row["product_id"],
        title=row["title"],
        supplier_sku=row["supplier_sku"],
        catalog_source_id=row["catalog_source_id"],
        catalog_source_display_name=None,
        lifecycle_status=row["lifecycle_status"],
        brand=row["brand"],
        category=row["category"],
        price=row["price"],
        currency=row["currency"],
        import_id=row["import_id"],
        source_row_number=row["source_row_number"],
        score=float(row["score"]),
        matched_fields=tuple(matched_fields),
    )


def _to_browser_item(product: SupplierProductModel) -> ProductBrowserItemDTO:
    return ProductBrowserItemDTO(
        id=product.id,
        title=product.title,
        supplier_sku=product.supplier_sku,
        catalog_source_id=product.catalog_source_id,
        catalog_source_display_name=None,
        lifecycle_status=product.lifecycle_status,
        brand=product.brand,
        category=product.category,
        price=product.price,
        currency=product.currency,
        import_id=product.import_id,
        source_row_number=product.source_row_number,
        updated_at=product.updated_at,
    )
