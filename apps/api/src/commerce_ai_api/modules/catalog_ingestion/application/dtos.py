from __future__ import annotations

from dataclasses import dataclass

from commerce_ai_api.modules.catalog.application.dtos import SupplierProductPageDTO
from commerce_ai_api.modules.catalog_ingestion.domain.status import ImportStatus


@dataclass(frozen=True)
class CreateCatalogSourceCommand:
    tenant_id: str
    actor_id: str
    display_name: str
    operation_id: str


@dataclass(frozen=True)
class CatalogSourceDTO:
    id: str
    tenant_id: str
    display_name: str
    active: bool
    created_at: str


@dataclass(frozen=True)
class CatalogSourceDisplayDTO:
    id: str
    display_name: str


@dataclass(frozen=True)
class CreateImportCommand:
    tenant_id: str
    actor_id: str
    catalog_source_id: str
    filename: str
    content_type: str
    content: bytes
    correlation_id: str


@dataclass(frozen=True)
class ImportCreatedDTO:
    import_id: str
    tenant_id: str
    status: ImportStatus


@dataclass(frozen=True)
class ImportReservationDTO:
    import_id: str
    tenant_id: str
    status: ImportStatus
    artifact_key: str
    operation_id: str
    correlation_id: str
    is_new: bool


@dataclass(frozen=True)
class ProcessImportCommand:
    import_id: str
    tenant_id: str
    operation_id: str
    correlation_id: str


@dataclass(frozen=True)
class ProcessImportResultDTO:
    import_id: str
    tenant_id: str
    status: ImportStatus
    accepted_count: int


@dataclass(frozen=True)
class PendingImportDispatchDTO:
    id: str
    import_id: str
    tenant_id: str
    operation_id: str
    correlation_id: str
    dispatch_attempt_id: str


@dataclass(frozen=True)
class StoredImportDTO:
    id: str
    tenant_id: str
    source_id: str
    status: ImportStatus
    artifact_key: str
    sha256: str
    byte_size: int
    content_type: str
    original_filename: str
    operation_id: str
    correlation_id: str
    accepted_count: int
    rejected_count: int


@dataclass(frozen=True)
class DispatchImportOutboxResultDTO:
    dispatched_count: int
    pending_count: int


@dataclass(frozen=True)
class ImportAuditEventViewDTO:
    event_type: str
    from_status: str | None
    to_status: str
    message: str
    created_at: str


@dataclass(frozen=True)
class ImportRowFailureDTO:
    source_row_number: int
    reason_code: str
    evidence_reference: str


@dataclass(frozen=True)
class ImportDetailDTO:
    import_id: str
    tenant_id: str
    status: ImportStatus
    original_filename: str
    content_type: str
    sha256: str
    byte_size: int
    accepted_count: int
    rejected_count: int
    products_page: SupplierProductPageDTO
    row_failures: tuple[ImportRowFailureDTO, ...]
    audit_history: tuple[ImportAuditEventViewDTO, ...]
