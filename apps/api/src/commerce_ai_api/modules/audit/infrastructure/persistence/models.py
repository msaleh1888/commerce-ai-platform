from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, ForeignKeyConstraint, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from commerce_ai_api.db.base import Base


class SupplierProductLifecycleAuditEventModel(Base):
    __tablename__ = "supplier_product_lifecycle_audit_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "catalog_source_id"],
            ["catalog_sources.tenant_id", "catalog_sources.id"],
            name="fk_supplier_product_lifecycle_audit_tenant_source",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "supplier_product_id", "catalog_source_id"],
            ["supplier_products.tenant_id", "supplier_products.id", "supplier_products.catalog_source_id"],
            name="fk_supplier_product_lifecycle_audit_tenant_product_source",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "import_id"],
            ["catalog_imports.tenant_id", "catalog_imports.id"],
            name="fk_supplier_product_lifecycle_audit_tenant_import",
            ondelete="RESTRICT",
        ),
        UniqueConstraint("tenant_id", "event_key", name="uq_supplier_product_lifecycle_audit_event_key"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(64), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    supplier_product_id: Mapped[str] = mapped_column(String(64), nullable=False)
    catalog_source_id: Mapped[str] = mapped_column(String(64), nullable=False)
    prior_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    new_status: Mapped[str] = mapped_column(String(32), nullable=False)
    import_id: Mapped[str] = mapped_column(String(64), nullable=False)
    source_row_number: Mapped[int] = mapped_column(Integer, nullable=False)
    operation_id: Mapped[str] = mapped_column(String(64), nullable=False)
    correlation_id: Mapped[str] = mapped_column(String(64), nullable=False)
    event_key: Mapped[str] = mapped_column(String(256), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
