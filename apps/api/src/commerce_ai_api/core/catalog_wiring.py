from __future__ import annotations

from sqlalchemy.orm import Session

from commerce_ai_api.modules.catalog.application.use_cases import BrowseSupplierProducts, GetSupplierProduct
from commerce_ai_api.modules.catalog.infrastructure.persistence.repositories import SupplierProductRepository
from commerce_ai_api.modules.catalog_ingestion.infrastructure.persistence.repositories import CatalogSourceRepository


def build_browse_supplier_products(db_session: Session) -> BrowseSupplierProducts:
    return BrowseSupplierProducts(SupplierProductRepository(db_session), CatalogSourceRepository(db_session))


def build_get_supplier_product(db_session: Session) -> GetSupplierProduct:
    return GetSupplierProduct(SupplierProductRepository(db_session), CatalogSourceRepository(db_session))
