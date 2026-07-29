"""Register all modular-monolith ORM tables with shared SQLAlchemy metadata."""

from __future__ import annotations


def load_persistence_models() -> None:
    from commerce_ai_api.modules.audit.infrastructure.persistence import models as audit_models
    from commerce_ai_api.modules.catalog.infrastructure.persistence import models as catalog_models
    from commerce_ai_api.modules.catalog_ingestion.infrastructure.persistence import models as import_models
    from commerce_ai_api.modules.identity.infrastructure.persistence import models as identity_models
    from commerce_ai_api.modules.tenancy.infrastructure.persistence import models as tenancy_models

    _ = (audit_models, catalog_models, identity_models, import_models, tenancy_models)
