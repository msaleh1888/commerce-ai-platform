from __future__ import annotations

from sqlalchemy.orm import Session

from commerce_ai_api.modules.catalog.infrastructure.persistence.repositories import SupplierProductRepository
from commerce_ai_api.modules.retrieval.application.use_cases import SearchProducts


def build_search_products(db_session: Session) -> SearchProducts:
    return SearchProducts(SupplierProductRepository(db_session))
