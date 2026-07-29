from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, DateTime, ForeignKeyConstraint, Integer, JSON, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from commerce_ai_api.db.base import Base


class SupplierProductModel(Base):
    __tablename__ = "supplier_products"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "import_id"],
            ["catalog_imports.tenant_id", "catalog_imports.id"],
            name="fk_supplier_products_tenant_import",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "catalog_source_id"],
            ["catalog_sources.tenant_id", "catalog_sources.id"],
            name="fk_supplier_products_tenant_catalog_source",
            ondelete="RESTRICT",
        ),
        UniqueConstraint("tenant_id", "id", name="uq_supplier_products_tenant_id"),
        UniqueConstraint(
            "tenant_id",
            "id",
            "catalog_source_id",
            name="uq_supplier_products_tenant_id_source",
        ),
        UniqueConstraint(
            "tenant_id",
            "catalog_source_id",
            "normalized_supplier_sku",
            name="uq_supplier_products_stable_source_sku",
        ),
        CheckConstraint("lifecycle_status IN ('active', 'inactive', 'unknown')", name="ck_supplier_products_lifecycle_status"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(64), nullable=False)
    catalog_source_id: Mapped[str] = mapped_column(String(64), nullable=False, default="browser_upload")
    normalized_supplier_sku: Mapped[str] = mapped_column(String(256), nullable=False, default="")
    lifecycle_status: Mapped[str] = mapped_column(String(32), nullable=False, default="unknown")
    import_id: Mapped[str] = mapped_column(String(64), nullable=False)
    source_row_number: Mapped[int] = mapped_column(Integer, nullable=False)
    supplier_sku: Mapped[str] = mapped_column(String(256), nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    brand: Mapped[str | None] = mapped_column(String(256), nullable=True)
    category: Mapped[str | None] = mapped_column(String(256), nullable=True)
    price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    gtin: Mapped[str | None] = mapped_column(String(64), nullable=True)
    manufacturer_part_number: Mapped[str | None] = mapped_column(String(256), nullable=True)
    raw_source: Mapped[dict[str, str]] = mapped_column(JSON, nullable=False)
    provenance: Mapped[dict[str, str | int]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class SupplierProductObservationModel(Base):
    __tablename__ = "supplier_product_observations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "import_id"],
            ["catalog_imports.tenant_id", "catalog_imports.id"],
            name="fk_supplier_product_observations_tenant_import",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "supplier_product_id"],
            ["supplier_products.tenant_id", "supplier_products.id"],
            name="fk_supplier_product_observations_tenant_product",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "catalog_source_id"],
            ["catalog_sources.tenant_id", "catalog_sources.id"],
            name="fk_supplier_product_observations_tenant_source",
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "supplier_product_id", "catalog_source_id"],
            ["supplier_products.tenant_id", "supplier_products.id", "supplier_products.catalog_source_id"],
            name="fk_supplier_product_observations_tenant_product_source",
            ondelete="RESTRICT",
        ),
        UniqueConstraint("tenant_id", "import_id", "source_row_number", name="uq_supplier_product_observations_import_row"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(64), nullable=False)
    supplier_product_id: Mapped[str] = mapped_column(String(64), nullable=False)
    catalog_source_id: Mapped[str] = mapped_column(String(64), nullable=False)
    import_id: Mapped[str] = mapped_column(String(64), nullable=False)
    source_row_number: Mapped[int] = mapped_column(Integer, nullable=False)
    supplier_sku: Mapped[str] = mapped_column(String(256), nullable=False)
    normalized_supplier_sku: Mapped[str] = mapped_column(String(256), nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    brand: Mapped[str | None] = mapped_column(String(256), nullable=True)
    category: Mapped[str | None] = mapped_column(String(256), nullable=True)
    price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    gtin: Mapped[str | None] = mapped_column(String(64), nullable=True)
    manufacturer_part_number: Mapped[str | None] = mapped_column(String(256), nullable=True)
    lifecycle_status: Mapped[str] = mapped_column(String(32), nullable=False)
    raw_source: Mapped[dict[str, str]] = mapped_column(JSON, nullable=False)
    provenance: Mapped[dict[str, str | int]] = mapped_column(JSON, nullable=False)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
