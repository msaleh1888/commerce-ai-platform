from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from commerce_ai_api.db.base import Base


class CatalogImportModel(Base):
    __tablename__ = "catalog_imports"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_catalog_imports_tenant_id"),
        UniqueConstraint("tenant_id", "source_id", "sha256", name="uq_catalog_imports_tenant_source_sha256"),
        ForeignKeyConstraint(
            ["tenant_id", "source_id"],
            ["catalog_sources.tenant_id", "catalog_sources.id"],
            name="fk_catalog_imports_tenant_catalog_source",
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "status IN ('created', 'artifact_stored', 'queued', 'processing', 'completed', 'failed', 'partial')",
            name="ck_catalog_imports_status",
        ),
        CheckConstraint("accepted_count >= 0 AND rejected_count >= 0", name="ck_catalog_imports_counts"),
        CheckConstraint("processing_attempt_count >= 0", name="ck_catalog_imports_processing_attempt_count"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(64), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    source_id: Mapped[str] = mapped_column(String(128), nullable=False)
    original_filename: Mapped[str] = mapped_column(String(512), nullable=False)
    content_type: Mapped[str] = mapped_column(String(128), nullable=False)
    artifact_key: Mapped[str] = mapped_column(Text, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    byte_size: Mapped[int] = mapped_column(Integer, nullable=False)
    accepted_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rejected_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    operation_id: Mapped[str] = mapped_column(String(64), nullable=False)
    correlation_id: Mapped[str] = mapped_column(String(64), nullable=False)
    processing_attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    processing_attempt_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    processing_lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class CatalogSourceModel(Base):
    __tablename__ = "catalog_sources"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_catalog_sources_tenant_id"),
        UniqueConstraint("tenant_id", "normalized_display_name", name="uq_catalog_sources_tenant_normalized_name"),
        UniqueConstraint("tenant_id", "create_operation_id", name="uq_catalog_sources_tenant_operation"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(64), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    normalized_display_name: Mapped[str] = mapped_column(String(256), nullable=False)
    display_name: Mapped[str] = mapped_column(String(256), nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_by_actor_id: Mapped[str] = mapped_column(String(64), nullable=False)
    create_operation_id: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ImportArtifactModel(Base):
    __tablename__ = "import_artifacts"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "import_id"],
            ["catalog_imports.tenant_id", "catalog_imports.id"],
            name="fk_import_artifacts_tenant_import",
            ondelete="CASCADE",
        ),
        UniqueConstraint("tenant_id", "import_id", name="uq_import_artifacts_tenant_import"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(64), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    import_id: Mapped[str] = mapped_column(String(64), nullable=False)
    storage_namespace: Mapped[str] = mapped_column(String(128), nullable=False)
    artifact_key: Mapped[str] = mapped_column(Text, nullable=False)
    provider_version_id: Mapped[str] = mapped_column(String(256), nullable=False)
    content_type: Mapped[str] = mapped_column(String(128), nullable=False)
    original_filename: Mapped[str] = mapped_column(String(512), nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    byte_size: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ImportLifecycleAuditEventModel(Base):
    __tablename__ = "import_lifecycle_audit_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "import_id"],
            ["catalog_imports.tenant_id", "catalog_imports.id"],
            name="fk_import_audit_tenant_import",
            ondelete="CASCADE",
        ),
        UniqueConstraint("tenant_id", "import_id", "event_type", name="uq_import_audit_effective_event"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(64), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    import_id: Mapped[str] = mapped_column(String(64), nullable=False)
    actor_id: Mapped[str] = mapped_column(String(64), nullable=False)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    from_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    to_status: Mapped[str] = mapped_column(String(32), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ImportRowOutcomeModel(Base):
    __tablename__ = "import_row_outcomes"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "import_id"],
            ["catalog_imports.tenant_id", "catalog_imports.id"],
            name="fk_import_row_outcomes_tenant_import",
            ondelete="CASCADE",
        ),
        UniqueConstraint("tenant_id", "import_id", "source_row_number", name="uq_import_row_outcomes_import_row"),
        CheckConstraint("outcome IN ('accepted', 'rejected')", name="ck_import_row_outcomes_outcome"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(64), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    import_id: Mapped[str] = mapped_column(String(64), nullable=False)
    source_row_number: Mapped[int] = mapped_column(Integer, nullable=False)
    outcome: Mapped[str] = mapped_column(String(16), nullable=False)
    reason_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    evidence_reference: Mapped[str] = mapped_column(String(128), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ImportDispatchOutboxModel(Base):
    __tablename__ = "import_dispatch_outbox"
    __table_args__ = (
        ForeignKeyConstraint(
            ["tenant_id", "import_id"],
            ["catalog_imports.tenant_id", "catalog_imports.id"],
            name="fk_import_outbox_tenant_import",
            ondelete="CASCADE",
        ),
        UniqueConstraint("tenant_id", "import_id", "operation_id", name="uq_import_dispatch_operation"),
        CheckConstraint("status IN ('pending', 'dispatching', 'dispatched')", name="ck_import_dispatch_status"),
        CheckConstraint("attempt_count >= 0", name="ck_import_dispatch_attempt_count"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(64), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    import_id: Mapped[str] = mapped_column(String(64), nullable=False)
    operation_id: Mapped[str] = mapped_column(String(64), nullable=False)
    correlation_id: Mapped[str] = mapped_column(String(64), nullable=False)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    attempt_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    dispatch_attempt_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    dispatch_lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    dispatched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
