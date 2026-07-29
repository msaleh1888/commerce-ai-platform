from __future__ import annotations

import csv
import json
import re
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from io import StringIO
from typing import Protocol
from uuid import uuid4
from dataclasses import replace

from commerce_ai_api.modules.catalog.application.contracts import SupplierProductReader
from commerce_ai_api.modules.catalog.application.dtos import SupplierProductPageDTO, UpsertSupplierProductCommand
from commerce_ai_api.modules.catalog_ingestion.application.dtos import (
    CatalogSourceDTO,
    CatalogSourceDisplayDTO,
    CreateCatalogSourceCommand,
    CreateImportCommand,
    DispatchImportOutboxResultDTO,
    ImportCreatedDTO,
    ImportReservationDTO,
    ProcessImportCommand,
    ProcessImportResultDTO,
    ImportDetailDTO,
    PendingImportDispatchDTO,
    StoredImportDTO,
)
from commerce_ai_api.modules.catalog_ingestion.application.contracts import CatalogSourceDisplayReader, UnitOfWork
from commerce_ai_api.modules.catalog_ingestion.application.errors import (
    CatalogSourceRequiredError,
    CatalogSourceUnavailableError,
    DuplicateImportContentError,
    ImportProcessingLeaseActiveError,
    ImportProcessingTransientError,
    InvalidImportContentError,
    UnsupportedImportMediaTypeError,
)
from commerce_ai_api.modules.catalog_ingestion.application.storage import ImportArtifactStorage
from commerce_ai_api.modules.catalog_ingestion.domain.status import ImportStatus


SUPPORTED_IMPORT_MEDIA_TYPES = frozenset({"text/csv", "application/json"})
MAX_IMPORT_BYTES = 50 * 1024 * 1024
MAX_IMPORT_ROWS = 50_000
MAX_IMPORT_COLUMNS = 256
MAX_IMPORT_FIELD_BYTES = 64 * 1024


class SupplierRowValidationError(Exception):
    def __init__(self, reason_code: str) -> None:
        super().__init__(reason_code)
        self.reason_code = reason_code


class ImportRepository(Protocol):
    def reserve_or_get_created(
        self,
        *,
        import_id: str,
        tenant_id: str,
        source_id: str,
        original_filename: str,
        content_type: str,
        artifact_key: str,
        sha256: str,
        byte_size: int,
        operation_id: str,
        correlation_id: str,
    ) -> ImportReservationDTO:
        ...

    def mark_failed(self, *, import_id: str, tenant_id: str, actor_id: str, message: str) -> None:
        ...

    def mark_queued_with_artifact(
        self,
        *,
        import_id: str,
        tenant_id: str,
        actor_id: str,
        original_filename: str,
        content_type: str,
        artifact_key: str,
        provider_version_id: str,
        sha256: str,
        byte_size: int,
        operation_id: str,
        correlation_id: str,
    ) -> None:
        ...

    def get_processing_artifact(self, *, import_id: str, tenant_id: str) -> StoredImportDTO | None:
        ...

    def mark_processing_once(self, *, import_id: str, tenant_id: str, actor_id: str, operation_id: str) -> str | None:
        ...

    def mark_completed_once(
        self, *, import_id: str, tenant_id: str, actor_id: str, accepted_count: int, processing_attempt_id: str
    ) -> bool:
        ...

    def mark_terminal_once(
        self,
        *,
        import_id: str,
        tenant_id: str,
        actor_id: str,
        status: ImportStatus,
        accepted_count: int,
        rejected_count: int,
        processing_attempt_id: str,
    ) -> bool:
        ...

    def record_row_outcome_once(
        self,
        *,
        import_id: str,
        tenant_id: str,
        source_row_number: int,
        outcome: str,
        reason_code: str | None,
    ) -> None:
        ...

    def mark_processing_failed_once(
        self,
        *,
        import_id: str,
        tenant_id: str,
        actor_id: str,
        message: str,
        processing_attempt_id: str,
    ) -> bool:
        ...

    def get_import(self, *, import_id: str, tenant_id: str) -> StoredImportDTO | None:
        ...

    def list_audit_events(self, *, import_id: str, tenant_id: str):
        ...

    def list_row_failures(self, *, import_id: str, tenant_id: str):
        ...

    def get_artifact_provider_version(self, *, import_id: str, tenant_id: str) -> str:
        ...

    def claim_pending_dispatches(self, *, tenant_id: str) -> tuple[PendingImportDispatchDTO, ...]:
        ...

    def claim_due_dispatches(self, *, batch_size: int) -> tuple[PendingImportDispatchDTO, ...]:
        ...

    def recover_expired_processing(self, *, batch_size: int) -> int:
        ...

    def mark_dispatch_dispatched(self, *, outbox_id: str, tenant_id: str, dispatch_attempt_id: str) -> None:
        ...

    def mark_dispatch_failed(
        self, *, outbox_id: str, tenant_id: str, dispatch_attempt_id: str, error_code: str
    ) -> None:
        ...


class CatalogSourceRepository(Protocol):
    def create_or_get_by_operation(
        self,
        *,
        source_id: str,
        tenant_id: str,
        display_name: str,
        normalized_display_name: str,
        actor_id: str,
        operation_id: str,
    ) -> CatalogSourceDTO:
        ...

    def list(self, *, tenant_id: str, active_only: bool) -> tuple[CatalogSourceDTO, ...]:
        ...

    def get_active(self, *, tenant_id: str, source_id: str) -> CatalogSourceDTO | None:
        ...

    def get_display_names(self, *, tenant_id: str, source_ids: tuple[str, ...]) -> dict[str, CatalogSourceDisplayDTO]:
        ...


class ImportTaskPublisher(Protocol):
    def publish_process_import(
        self, *, import_id: str, tenant_id: str, operation_id: str, correlation_id: str
    ) -> None:
        ...


class SupplierProductImportUpsert(Protocol):
    def execute(self, command: UpsertSupplierProductCommand):
        ...


class ImportOutboxDispatcher(Protocol):
    def execute(self, *, tenant_id: str) -> DispatchImportOutboxResultDTO:
        ...


class CreateCatalogSource:
    def __init__(self, sources: CatalogSourceRepository, unit_of_work: UnitOfWork) -> None:
        self._sources = sources
        self._unit_of_work = unit_of_work

    def execute(self, command: CreateCatalogSourceCommand) -> CatalogSourceDTO:
        display_name = _normalize_display_name(command.display_name)
        normalized_display_name = display_name.casefold()
        with self._unit_of_work:
            return self._sources.create_or_get_by_operation(
                source_id=f"catalog_source_{uuid4().hex}",
                tenant_id=command.tenant_id,
                display_name=display_name,
                normalized_display_name=normalized_display_name,
                actor_id=command.actor_id,
                operation_id=command.operation_id,
            )


class ListCatalogSources:
    def __init__(self, sources: CatalogSourceRepository, unit_of_work: UnitOfWork) -> None:
        self._sources = sources
        self._unit_of_work = unit_of_work

    def execute(self, *, tenant_id: str, active_only: bool = True) -> tuple[CatalogSourceDTO, ...]:
        with self._unit_of_work:
            return self._sources.list(tenant_id=tenant_id, active_only=active_only)


class CreateImport:
    def __init__(
        self,
        imports: ImportRepository | None = None,
        sources: CatalogSourceRepository | None = None,
        artifact_storage: ImportArtifactStorage | None = None,
        unit_of_work: UnitOfWork | None = None,
        outbox_dispatcher: ImportOutboxDispatcher | None = None,
    ) -> None:
        self._imports = imports
        self._sources = sources
        self._artifact_storage = artifact_storage
        self._unit_of_work = unit_of_work
        self._outbox_dispatcher = outbox_dispatcher

    def execute(self, command: CreateImportCommand) -> ImportCreatedDTO:
        if not command.catalog_source_id:
            raise CatalogSourceRequiredError
        if command.content_type not in SUPPORTED_IMPORT_MEDIA_TYPES:
            raise UnsupportedImportMediaTypeError

        validate_initial_import_content(content=command.content, content_type=command.content_type)

        if self._imports is None or self._sources is None or self._artifact_storage is None or self._unit_of_work is None:
            raise NotImplementedError("CreateImport requires repository, storage, and unit-of-work wiring.")

        import_id = f"import_{uuid4().hex}"
        operation_id = f"operation_{uuid4().hex}"
        content_hash = sha256(command.content).hexdigest()
        byte_size = len(command.content)
        source_id = command.catalog_source_id
        artifact_key = f"imports/{command.tenant_id}/{source_id}/{content_hash}"

        with self._unit_of_work:
            if self._sources.get_active(tenant_id=command.tenant_id, source_id=source_id) is None:
                raise CatalogSourceUnavailableError
            reservation = self._imports.reserve_or_get_created(
                import_id=import_id,
                tenant_id=command.tenant_id,
                source_id=source_id,
                original_filename=command.filename,
                content_type=command.content_type,
                artifact_key=artifact_key,
                sha256=content_hash,
                byte_size=byte_size,
                operation_id=operation_id,
                correlation_id=command.correlation_id,
            )

        if not reservation.is_new and reservation.status != ImportStatus.CREATED:
            raise DuplicateImportContentError(import_id=reservation.import_id, status=reservation.status)

        try:
            stored_artifact = self._artifact_storage.recover_original(
                key=reservation.artifact_key,
                sha256=content_hash,
                byte_size=byte_size,
            )
            if stored_artifact is None:
                stored_artifact = self._artifact_storage.put_original_once(
                    key=reservation.artifact_key,
                    content=command.content,
                    content_type=command.content_type,
                    sha256=content_hash,
                    byte_size=byte_size,
                    tenant_id=command.tenant_id,
                    import_id=reservation.import_id,
                )
        except Exception:
            with self._unit_of_work:
                self._imports.mark_failed(
                    import_id=reservation.import_id,
                    tenant_id=command.tenant_id,
                    actor_id=command.actor_id,
                    message="Import artifact storage failed.",
                )
            raise

        with self._unit_of_work:
            self._imports.mark_queued_with_artifact(
                import_id=reservation.import_id,
                tenant_id=command.tenant_id,
                actor_id=command.actor_id,
                original_filename=command.filename,
                content_type=command.content_type,
                artifact_key=stored_artifact.key,
                provider_version_id=stored_artifact.provider_version_id,
                sha256=stored_artifact.sha256,
                byte_size=stored_artifact.byte_size,
                operation_id=reservation.operation_id,
                correlation_id=reservation.correlation_id,
            )

        if self._outbox_dispatcher is not None:
            self._outbox_dispatcher.execute(tenant_id=command.tenant_id)

        return ImportCreatedDTO(
            import_id=reservation.import_id,
            tenant_id=command.tenant_id,
            status=ImportStatus.QUEUED,
        )


class ProcessImport:
    def __init__(
        self,
        imports: ImportRepository,
        supplier_products: SupplierProductImportUpsert,
        artifact_storage: ImportArtifactStorage,
        unit_of_work: UnitOfWork,
    ) -> None:
        self._imports = imports
        self._supplier_products = supplier_products
        self._artifact_storage = artifact_storage
        self._unit_of_work = unit_of_work

    def execute(self, command: ProcessImportCommand) -> ProcessImportResultDTO:
        try:
            return self._execute(command)
        except (ImportProcessingLeaseActiveError, ImportProcessingTransientError):
            raise
        except Exception as error:
            if self._unit_of_work.is_transient_error(error):
                raise ImportProcessingTransientError("Import processing infrastructure is temporarily unavailable.") from error
            raise

    def _execute(self, command: ProcessImportCommand) -> ProcessImportResultDTO:
        with self._unit_of_work:
            stored_import = self._imports.get_processing_artifact(import_id=command.import_id, tenant_id=command.tenant_id)
            if stored_import is None:
                raise ValueError("Import not found for tenant.")
            if stored_import.status == ImportStatus.COMPLETED:
                return ProcessImportResultDTO(
                    import_id=command.import_id,
                    tenant_id=command.tenant_id,
                    status=ImportStatus.COMPLETED,
                    accepted_count=stored_import.accepted_count,
                )
            if stored_import.operation_id != command.operation_id or stored_import.correlation_id != command.correlation_id:
                raise ValueError("Import task payload does not match the durable operation.")
            processing_attempt_id = self._imports.mark_processing_once(
                import_id=command.import_id,
                tenant_id=command.tenant_id,
                actor_id="system_worker",
                operation_id=command.operation_id,
            )
            if processing_attempt_id is None:
                current_import = self._imports.get_processing_artifact(
                    import_id=command.import_id,
                    tenant_id=command.tenant_id,
                )
                if current_import is not None and current_import.status == ImportStatus.PROCESSING:
                    raise ImportProcessingLeaseActiveError(300)
                return ProcessImportResultDTO(
                    import_id=command.import_id,
                    tenant_id=command.tenant_id,
                    status=current_import.status if current_import is not None else stored_import.status,
                    accepted_count=(
                        current_import.accepted_count if current_import is not None else stored_import.accepted_count
                    ),
                )
            artifact_key = stored_import.artifact_key
            provider_version_id = self._imports.get_artifact_provider_version(
                import_id=stored_import.id,
                tenant_id=stored_import.tenant_id,
            )
            content_type = stored_import.content_type

        try:
            content = self._artifact_storage.read_recorded_version(
                key=artifact_key,
                provider_version_id=provider_version_id,
                sha256=stored_import.sha256,
                byte_size=stored_import.byte_size,
            )
            raw_rows = _parse_rows(content, content_type)
            accepted = 0
            rejected = 0

            with self._unit_of_work:
                for row_number, raw_row in enumerate(raw_rows, start=1):
                    try:
                        normalized = _normalize_supplier_row(raw_row)
                    except SupplierRowValidationError as error:
                        self._imports.record_row_outcome_once(
                            import_id=command.import_id,
                            tenant_id=command.tenant_id,
                            source_row_number=row_number,
                            outcome="rejected",
                            reason_code=error.reason_code,
                        )
                        rejected += 1
                        continue
                    self._supplier_products.execute(
                        UpsertSupplierProductCommand(
                            tenant_id=command.tenant_id,
                            catalog_source_id=stored_import.source_id,
                            import_id=command.import_id,
                            source_row_number=row_number,
                            supplier_sku=normalized["supplier_sku"],
                            title=normalized["title"],
                            brand=normalized.get("brand"),
                            category=normalized.get("category"),
                            price=Decimal(normalized["price"]),
                            currency=normalized["currency"],
                            gtin=normalized.get("gtin"),
                            manufacturer_part_number=normalized.get("manufacturer_part_number"),
                            lifecycle_status=normalized.get("availability_status", "unknown"),
                            raw_source=raw_row,
                            provenance={
                                "mappingVersion": "m4_supplier_v1",
                                "sourceRowNumber": row_number,
                                "importId": command.import_id,
                            },
                            operation_id=command.operation_id,
                            correlation_id=command.correlation_id,
                        )
                    )
                    self._imports.record_row_outcome_once(
                        import_id=command.import_id,
                        tenant_id=command.tenant_id,
                        source_row_number=row_number,
                        outcome="accepted",
                        reason_code=None,
                    )
                    accepted += 1
                status = (
                    ImportStatus.COMPLETED
                    if rejected == 0
                    else ImportStatus.PARTIAL
                    if accepted > 0
                    else ImportStatus.FAILED
                )
                if not self._imports.mark_terminal_once(
                    import_id=command.import_id,
                    tenant_id=command.tenant_id,
                    actor_id="system_worker",
                    status=status,
                    accepted_count=accepted,
                    rejected_count=rejected,
                    processing_attempt_id=processing_attempt_id,
                ):
                    raise ImportProcessingLeaseActiveError(300)
        except (InvalidOperation, UnicodeError, json.JSONDecodeError, csv.Error, ValueError, KeyError):
            with self._unit_of_work:
                failed = self._imports.mark_processing_failed_once(
                    import_id=command.import_id,
                    tenant_id=command.tenant_id,
                    actor_id="system_worker",
                    message="Import content could not be processed safely.",
                    processing_attempt_id=processing_attempt_id,
                )
                if not failed:
                    raise ImportProcessingLeaseActiveError(300)
            return ProcessImportResultDTO(
                import_id=command.import_id,
                tenant_id=command.tenant_id,
                status=ImportStatus.FAILED,
                accepted_count=0,
            )
        except ImportProcessingTransientError:
            raise

        return ProcessImportResultDTO(
            import_id=command.import_id,
            tenant_id=command.tenant_id,
            status=status,
            accepted_count=accepted,
        )

class DispatchPendingImportOutbox:
    def __init__(
        self,
        imports: ImportRepository,
        publisher: ImportTaskPublisher,
        unit_of_work: UnitOfWork | None = None,
    ) -> None:
        self._imports = imports
        self._publisher = publisher
        self._unit_of_work = unit_of_work

    def execute(self, *, tenant_id: str) -> DispatchImportOutboxResultDTO:
        if self._unit_of_work is None:
            raise RuntimeError("Import outbox dispatch requires a unit of work.")
        with self._unit_of_work:
            pending = self._imports.claim_pending_dispatches(tenant_id=tenant_id)
        return _dispatch_import_records(
            imports=self._imports,
            publisher=self._publisher,
            unit_of_work=self._unit_of_work,
            records=pending,
        )


class DispatchDueImportOutbox:
    def __init__(
        self,
        imports: ImportRepository,
        publisher: ImportTaskPublisher,
        unit_of_work: UnitOfWork,
    ) -> None:
        self._imports = imports
        self._publisher = publisher
        self._unit_of_work = unit_of_work

    def execute(self, *, batch_size: int = 100) -> DispatchImportOutboxResultDTO:
        if batch_size < 1 or batch_size > 500:
            raise ValueError("Dispatch batch size must be between 1 and 500.")
        with self._unit_of_work:
            self._imports.recover_expired_processing(batch_size=batch_size)
        with self._unit_of_work:
            records = self._imports.claim_due_dispatches(batch_size=batch_size)
        return _dispatch_import_records(
            imports=self._imports,
            publisher=self._publisher,
            unit_of_work=self._unit_of_work,
            records=records,
        )


def _dispatch_import_records(
    *,
    imports: ImportRepository,
    publisher: ImportTaskPublisher,
    unit_of_work: UnitOfWork | None,
    records: tuple[PendingImportDispatchDTO, ...],
) -> DispatchImportOutboxResultDTO:
        dispatched_count = 0
        for record in records:
            try:
                publisher.publish_process_import(
                    import_id=record.import_id,
                    tenant_id=record.tenant_id,
                    operation_id=record.operation_id,
                    correlation_id=record.correlation_id,
                )
            except Exception:
                if unit_of_work is None:
                    imports.mark_dispatch_failed(
                        outbox_id=record.id,
                        tenant_id=record.tenant_id,
                        dispatch_attempt_id=record.dispatch_attempt_id,
                        error_code="broker_publish_failed",
                    )
                else:
                    with unit_of_work:
                        imports.mark_dispatch_failed(
                            outbox_id=record.id,
                            tenant_id=record.tenant_id,
                            dispatch_attempt_id=record.dispatch_attempt_id,
                            error_code="broker_publish_failed",
                        )
                continue
            if unit_of_work is None:
                imports.mark_dispatch_dispatched(
                    outbox_id=record.id,
                    tenant_id=record.tenant_id,
                    dispatch_attempt_id=record.dispatch_attempt_id,
                )
            else:
                with unit_of_work:
                    imports.mark_dispatch_dispatched(
                        outbox_id=record.id,
                        tenant_id=record.tenant_id,
                        dispatch_attempt_id=record.dispatch_attempt_id,
                    )
            dispatched_count += 1

        return DispatchImportOutboxResultDTO(
            dispatched_count=dispatched_count,
            pending_count=len(records) - dispatched_count,
        )


def _parse_rows(content: bytes, content_type: str) -> list[dict[str, str]]:
    text = content.decode("utf-8-sig")
    if content_type == "application/json":
        parsed = json.loads(text)
        if not isinstance(parsed, list):
            raise ValueError("JSON catalog import must be an array.")
        return [{str(key): str(value) for key, value in row.items()} for row in parsed]

    return [dict(row) for row in csv.DictReader(StringIO(text))]


def validate_initial_import_content(*, content: bytes, content_type: str) -> None:
    if len(content) > MAX_IMPORT_BYTES:
        raise InvalidImportContentError("Catalog imports cannot exceed 50 MiB.")

    try:
        text = content.decode("utf-8-sig" if content_type == "text/csv" else "utf-8")
    except UnicodeDecodeError as error:
        raise InvalidImportContentError("Catalog imports must use UTF-8 encoding.") from error

    if content_type == "application/json":
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError as error:
            raise InvalidImportContentError("JSON catalog imports must be an array of objects.") from error
        if not isinstance(parsed, list) or any(not isinstance(row, dict) for row in parsed):
            raise InvalidImportContentError("JSON catalog imports must be an array of objects.")
        if len(parsed) > MAX_IMPORT_ROWS:
            raise InvalidImportContentError("Catalog imports cannot contain more than 50,000 rows.")
        for row in parsed:
            if len(row) > MAX_IMPORT_COLUMNS:
                raise InvalidImportContentError("Catalog imports cannot contain more than 256 columns.")
            if any(len(str(value).encode("utf-8")) > MAX_IMPORT_FIELD_BYTES for value in row.values()):
                raise InvalidImportContentError("Catalog import fields cannot exceed 64 KiB.")
        return

    reader = csv.reader(StringIO(text, newline=""), delimiter=",")
    try:
        header = next(reader)
    except StopIteration as error:
        raise InvalidImportContentError("CSV catalog imports must include a header row.") from error
    if not header or len(header) > MAX_IMPORT_COLUMNS:
        raise InvalidImportContentError("CSV catalog imports must include at most 256 header columns.")
    if any(len(value.encode("utf-8")) > MAX_IMPORT_FIELD_BYTES for value in header):
        raise InvalidImportContentError("Catalog import fields cannot exceed 64 KiB.")
    header_names = {value.strip().lower() for value in header}
    required_header_groups = (
        {"supplier_sku", "sku"},
        {"title", "name", "product_name"},
        {"price"},
        {"currency"},
    )
    if any(header_names.isdisjoint(aliases) for aliases in required_header_groups):
        raise InvalidImportContentError(
            "CSV catalog imports require supplier_sku, title, price, and currency headers."
        )

    row_count = 0
    for row in reader:
        row_count += 1
        if row_count > MAX_IMPORT_ROWS:
            raise InvalidImportContentError("Catalog imports cannot contain more than 50,000 rows.")
        if len(row) != len(header):
            raise InvalidImportContentError("CSV catalog imports must use consistent comma-delimited rows.")
        if any(len(value.encode("utf-8")) > MAX_IMPORT_FIELD_BYTES for value in row):
            raise InvalidImportContentError("Catalog import fields cannot exceed 64 KiB.")


def _first_value(row: dict[str, str], *names: str) -> str | None:
    for name in names:
        value = row.get(name)
        if value is not None and value != "":
            return value
    return None


def _normalize_display_name(display_name: str) -> str:
    normalized = re.sub(r"\s+", " ", display_name.strip())
    if not normalized:
        raise ValueError("Catalog source display name is required.")
    if len(normalized) > 256:
        raise ValueError("Catalog source display name cannot exceed 256 characters.")
    return normalized


def _normalize_supplier_row(row: dict[str, str]) -> dict[str, str]:
    supplier_sku = _first_value(row, "supplier_sku", "sku")
    title = _first_value(row, "title", "name", "product_name")
    price = _first_value(row, "price")
    currency = _first_value(row, "currency")
    if supplier_sku is None or title is None or price is None or currency is None:
        raise SupplierRowValidationError("missing_required_field")

    normalized = {
        "supplier_sku": supplier_sku,
        "title": title,
        "price": price,
        "currency": currency,
        "availability_status": _normalize_availability_status(row.get("availability_status")),
    }
    optional = {
        "brand": _first_value(row, "brand"),
        "category": _first_value(row, "category"),
        "gtin": _first_value(row, "gtin", "ean", "upc"),
        "manufacturer_part_number": _first_value(row, "manufacturer_part_number", "mpn"),
    }
    normalized.update({key: value for key, value in optional.items() if value is not None})
    return normalized


def _normalize_availability_status(value: str | None) -> str:
    if value is None:
        return "unknown"
    normalized = re.sub(r"\s+", " ", value.strip()).casefold()
    if normalized == "":
        return "unknown"
    if normalized in {"active", "inactive"}:
        return normalized
    raise SupplierRowValidationError("unsupported_availability_status")


class GetImportDetail:
    def __init__(
        self,
        imports: ImportRepository,
        supplier_products: SupplierProductReader,
        source_display_reader: CatalogSourceDisplayReader,
    ) -> None:
        self._imports = imports
        self._supplier_products = supplier_products
        self._source_display_reader = source_display_reader

    def execute(
        self,
        *,
        import_id: str,
        tenant_id: str,
        after_row: int | None = None,
        limit: int = 50,
    ) -> ImportDetailDTO | None:
        stored_import = self._imports.get_import(import_id=import_id, tenant_id=tenant_id)
        if stored_import is None:
            return None
        products_page = self._supplier_products.list_for_import(
            tenant_id=tenant_id,
            import_id=import_id,
            after_row=after_row,
            limit=limit,
        )
        source_ids = tuple(sorted({product.catalog_source_id for product in products_page.items}))
        source_names = self._source_display_reader.get_display_names(tenant_id=tenant_id, source_ids=source_ids)
        return ImportDetailDTO(
            import_id=stored_import.id,
            tenant_id=stored_import.tenant_id,
            status=stored_import.status,
            original_filename=stored_import.original_filename,
            content_type=stored_import.content_type,
            sha256=stored_import.sha256,
            byte_size=stored_import.byte_size,
            accepted_count=stored_import.accepted_count,
            rejected_count=stored_import.rejected_count,
            products_page=SupplierProductPageDTO(
                items=tuple(
                    replace(
                        product,
                        catalog_source_display_name=(
                            source_names[product.catalog_source_id].display_name
                            if product.catalog_source_id in source_names
                            else None
                        ),
                    )
                    for product in products_page.items
                ),
                next_after_row=products_page.next_after_row,
                limit=products_page.limit,
            ),
            row_failures=self._imports.list_row_failures(tenant_id=tenant_id, import_id=import_id),
            audit_history=self._imports.list_audit_events(tenant_id=tenant_id, import_id=import_id),
        )
