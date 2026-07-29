from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

from sqlalchemy import and_, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from commerce_ai_api.modules.catalog_ingestion.infrastructure.persistence.models import (
    CatalogImportModel,
    CatalogSourceModel,
    ImportArtifactModel,
    ImportDispatchOutboxModel,
    ImportLifecycleAuditEventModel,
    ImportRowOutcomeModel,
)
from commerce_ai_api.modules.catalog_ingestion.application.dtos import (
    CatalogSourceDTO,
    CatalogSourceDisplayDTO,
    ImportAuditEventViewDTO,
    ImportRowFailureDTO,
    ImportReservationDTO,
    PendingImportDispatchDTO,
    StoredImportDTO,
)
from commerce_ai_api.modules.catalog_ingestion.domain.status import ImportStatus


class CatalogSourceRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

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
        existing_operation = self._session.scalar(
            select(CatalogSourceModel).where(
                CatalogSourceModel.tenant_id == tenant_id,
                CatalogSourceModel.create_operation_id == operation_id,
            )
        )
        if existing_operation is not None:
            return _to_catalog_source_dto(existing_operation)

        existing_name = self._session.scalar(
            select(CatalogSourceModel).where(
                CatalogSourceModel.tenant_id == tenant_id,
                CatalogSourceModel.normalized_display_name == normalized_display_name,
            )
        )
        if existing_name is not None:
            return _to_catalog_source_dto(existing_name)

        now = datetime.now(UTC)
        source = CatalogSourceModel(
            id=source_id,
            tenant_id=tenant_id,
            normalized_display_name=normalized_display_name,
            display_name=display_name,
            active=True,
            created_by_actor_id=actor_id,
            create_operation_id=operation_id,
            created_at=now,
        )
        savepoint = self._session.begin_nested()
        try:
            self._session.add(source)
            self._session.flush()
            savepoint.commit()
        except IntegrityError:
            savepoint.rollback()
            existing_operation = self._session.scalar(
                select(CatalogSourceModel).where(
                    CatalogSourceModel.tenant_id == tenant_id,
                    CatalogSourceModel.create_operation_id == operation_id,
                )
            )
            if existing_operation is not None:
                return _to_catalog_source_dto(existing_operation)
            raise
        return _to_catalog_source_dto(source)

    def list(self, *, tenant_id: str, active_only: bool) -> tuple[CatalogSourceDTO, ...]:
        statement = select(CatalogSourceModel).where(CatalogSourceModel.tenant_id == tenant_id)
        if active_only:
            statement = statement.where(CatalogSourceModel.active.is_(True))
        sources = self._session.scalars(statement.order_by(CatalogSourceModel.display_name, CatalogSourceModel.id)).all()
        return tuple(_to_catalog_source_dto(source) for source in sources)

    def get_active(self, *, tenant_id: str, source_id: str) -> CatalogSourceDTO | None:
        source = self._session.scalar(
            select(CatalogSourceModel).where(
                CatalogSourceModel.tenant_id == tenant_id,
                CatalogSourceModel.id == source_id,
                CatalogSourceModel.active.is_(True),
            )
        )
        return _to_catalog_source_dto(source) if source is not None else None

    def get_display_names(self, *, tenant_id: str, source_ids: tuple[str, ...]) -> dict[str, CatalogSourceDisplayDTO]:
        if not source_ids:
            return {}
        sources = self._session.scalars(
            select(CatalogSourceModel).where(
                CatalogSourceModel.tenant_id == tenant_id,
                CatalogSourceModel.id.in_(set(source_ids)),
            )
        ).all()
        return {
            source.id: CatalogSourceDisplayDTO(id=source.id, display_name=source.display_name)
            for source in sources
        }


class CatalogImportRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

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
        existing = self._session.scalar(
            select(CatalogImportModel).where(
                CatalogImportModel.tenant_id == tenant_id,
                CatalogImportModel.source_id == source_id,
                CatalogImportModel.sha256 == sha256,
            )
        )
        if existing is not None:
            return ImportReservationDTO(
                import_id=existing.id,
                tenant_id=existing.tenant_id,
                status=existing.status,
                artifact_key=existing.artifact_key,
                operation_id=existing.operation_id,
                correlation_id=existing.correlation_id,
                is_new=False,
            )
        now = datetime.now(UTC)
        self._session.add(
            CatalogImportModel(
                id=import_id,
                tenant_id=tenant_id,
                source_id=source_id,
                original_filename=original_filename,
                content_type=content_type,
                artifact_key=artifact_key,
                sha256=sha256,
                byte_size=byte_size,
                accepted_count=0,
                rejected_count=0,
                status=ImportStatus.CREATED,
                operation_id=operation_id,
                correlation_id=correlation_id,
                processing_attempt_count=0,
                processing_attempt_id=None,
                processing_lease_expires_at=None,
                created_at=now,
                updated_at=now,
            )
        )
        return ImportReservationDTO(
            import_id=import_id,
            tenant_id=tenant_id,
            status=ImportStatus.CREATED,
            artifact_key=artifact_key,
            operation_id=operation_id,
            correlation_id=correlation_id,
            is_new=True,
        )

    def mark_failed(self, *, import_id: str, tenant_id: str, actor_id: str, message: str) -> None:
        stored_import = self._get_model(import_id=import_id, tenant_id=tenant_id)
        if stored_import is None or stored_import.status != ImportStatus.CREATED:
            return
        now = datetime.now(UTC)
        stored_import.status = ImportStatus.FAILED
        stored_import.updated_at = now
        self._session.add(
            ImportLifecycleAuditEventModel(
                id=f"import_audit_{uuid4().hex}",
                tenant_id=tenant_id,
                import_id=import_id,
                actor_id=actor_id,
                event_type="import_failed",
                from_status="created",
                to_status="failed",
                message=message,
                created_at=now,
            )
        )

    def _get_model(self, *, import_id: str, tenant_id: str) -> CatalogImportModel | None:
        return self._session.scalar(
            select(CatalogImportModel).where(CatalogImportModel.id == import_id, CatalogImportModel.tenant_id == tenant_id)
        )

    def get_processing_artifact(self, *, import_id: str, tenant_id: str) -> StoredImportDTO | None:
        stored_import = self._get_model(import_id=import_id, tenant_id=tenant_id)
        return _to_stored_import_dto(stored_import) if stored_import is not None else None

    def mark_processing_once(
        self, *, import_id: str, tenant_id: str, actor_id: str, operation_id: str
    ) -> str | None:
        now = datetime.now(UTC)
        lease_expires_at = now + timedelta(minutes=5)
        processing_attempt_id = f"import_attempt_{uuid4().hex}"
        claimed = self._session.execute(
            update(CatalogImportModel)
            .where(
                CatalogImportModel.id == import_id,
                CatalogImportModel.tenant_id == tenant_id,
                CatalogImportModel.operation_id == operation_id,
                or_(
                    CatalogImportModel.status == ImportStatus.QUEUED,
                    and_(
                        CatalogImportModel.status == ImportStatus.PROCESSING,
                        CatalogImportModel.processing_lease_expires_at <= now,
                    ),
                ),
            )
            .values(
                status=ImportStatus.PROCESSING,
                processing_attempt_count=CatalogImportModel.processing_attempt_count + 1,
                processing_attempt_id=processing_attempt_id,
                processing_lease_expires_at=lease_expires_at,
                updated_at=now,
            )
            .execution_options(synchronize_session=False)
        ).rowcount
        if claimed != 1:
            return None
        existing_event = self._session.scalar(
            select(ImportLifecycleAuditEventModel.id).where(
                ImportLifecycleAuditEventModel.tenant_id == tenant_id,
                ImportLifecycleAuditEventModel.import_id == import_id,
                ImportLifecycleAuditEventModel.event_type == "import_processing",
            )
        )
        if existing_event is None:
            self._session.add(
                ImportLifecycleAuditEventModel(
                    id=f"import_audit_{uuid4().hex}",
                    tenant_id=tenant_id,
                    import_id=import_id,
                    actor_id=actor_id,
                    event_type="import_processing",
                    from_status="queued",
                    to_status="processing",
                    message="Import processing started.",
                    created_at=now,
                )
            )
        return processing_attempt_id

    def mark_completed_once(
        self, *, import_id: str, tenant_id: str, actor_id: str, accepted_count: int, processing_attempt_id: str
    ) -> bool:
        return self.mark_terminal_once(
            import_id=import_id,
            tenant_id=tenant_id,
            actor_id=actor_id,
            status=ImportStatus.COMPLETED,
            accepted_count=accepted_count,
            rejected_count=0,
            processing_attempt_id=processing_attempt_id,
        )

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
        now = datetime.now(UTC)
        transitioned = self._session.execute(
            update(CatalogImportModel)
            .where(
                CatalogImportModel.id == import_id,
                CatalogImportModel.tenant_id == tenant_id,
                CatalogImportModel.status == ImportStatus.PROCESSING,
                CatalogImportModel.processing_attempt_id == processing_attempt_id,
            )
            .values(
                status=status,
                accepted_count=accepted_count,
                rejected_count=rejected_count,
                processing_attempt_id=None,
                processing_lease_expires_at=None,
                updated_at=now,
            )
            .execution_options(synchronize_session=False)
        ).rowcount
        if transitioned != 1:
            return False
        self._session.add(
            ImportLifecycleAuditEventModel(
                id=f"import_audit_{uuid4().hex}",
                tenant_id=tenant_id,
                import_id=import_id,
                actor_id=actor_id,
                event_type=f"import_{status.value}",
                from_status="processing",
                to_status=status.value,
                message="Import processing completed." if status == ImportStatus.COMPLETED else f"Import processing finished with {status.value} status.",
                created_at=now,
            )
        )
        return True

    def record_row_outcome_once(
        self,
        *,
        import_id: str,
        tenant_id: str,
        source_row_number: int,
        outcome: str,
        reason_code: str | None,
    ) -> None:
        existing = self._session.scalar(
            select(ImportRowOutcomeModel.id).where(
                ImportRowOutcomeModel.tenant_id == tenant_id,
                ImportRowOutcomeModel.import_id == import_id,
                ImportRowOutcomeModel.source_row_number == source_row_number,
            )
        )
        if existing is not None:
            return
        self._session.add(
            ImportRowOutcomeModel(
                id=f"import_row_outcome_{uuid4().hex}",
                tenant_id=tenant_id,
                import_id=import_id,
                source_row_number=source_row_number,
                outcome=outcome,
                reason_code=reason_code,
                evidence_reference=f"row:{source_row_number}",
                created_at=datetime.now(UTC),
            )
        )

    def mark_processing_failed_once(
        self,
        *,
        import_id: str,
        tenant_id: str,
        actor_id: str,
        message: str,
        processing_attempt_id: str,
    ) -> bool:
        now = datetime.now(UTC)
        transitioned = self._session.execute(
            update(CatalogImportModel)
            .where(
                CatalogImportModel.id == import_id,
                CatalogImportModel.tenant_id == tenant_id,
                CatalogImportModel.status == ImportStatus.PROCESSING,
                CatalogImportModel.processing_attempt_id == processing_attempt_id,
            )
            .values(
                status=ImportStatus.FAILED,
                accepted_count=0,
                rejected_count=0,
                processing_attempt_id=None,
                processing_lease_expires_at=None,
                updated_at=now,
            )
        ).rowcount
        if transitioned != 1:
            return False
        self._session.add(
            ImportLifecycleAuditEventModel(
                id=f"import_audit_{uuid4().hex}",
                tenant_id=tenant_id,
                import_id=import_id,
                actor_id=actor_id,
                event_type="import_failed",
                from_status="processing",
                to_status="failed",
                message=message,
                created_at=now,
            )
        )
        return True

    def get_import(self, *, import_id: str, tenant_id: str) -> StoredImportDTO | None:
        return self.get_processing_artifact(import_id=import_id, tenant_id=tenant_id)

    def list_audit_events(self, *, import_id: str, tenant_id: str) -> tuple[ImportAuditEventViewDTO, ...]:
        events = self._session.scalars(
            select(ImportLifecycleAuditEventModel)
            .where(
                ImportLifecycleAuditEventModel.import_id == import_id,
                ImportLifecycleAuditEventModel.tenant_id == tenant_id,
            )
            .order_by(ImportLifecycleAuditEventModel.created_at)
        ).all()
        return tuple(
            ImportAuditEventViewDTO(
                event_type=event.event_type,
                from_status=event.from_status,
                to_status=event.to_status,
                message=event.message,
                created_at=event.created_at.isoformat(),
            )
            for event in events
        )

    def list_row_failures(self, *, import_id: str, tenant_id: str) -> tuple[ImportRowFailureDTO, ...]:
        outcomes = self._session.scalars(
            select(ImportRowOutcomeModel)
            .where(
                ImportRowOutcomeModel.import_id == import_id,
                ImportRowOutcomeModel.tenant_id == tenant_id,
                ImportRowOutcomeModel.outcome == "rejected",
            )
            .order_by(ImportRowOutcomeModel.source_row_number)
        ).all()
        return tuple(
            ImportRowFailureDTO(
                source_row_number=outcome.source_row_number,
                reason_code=outcome.reason_code or "row_rejected",
                evidence_reference=outcome.evidence_reference,
            )
            for outcome in outcomes
        )

    def get_artifact_provider_version(self, *, import_id: str, tenant_id: str) -> str:
        artifact = self._session.scalar(
            select(ImportArtifactModel).where(
                ImportArtifactModel.import_id == import_id,
                ImportArtifactModel.tenant_id == tenant_id,
            )
        )
        if artifact is None:
            raise ValueError("Import artifact not found for tenant.")
        return artifact.provider_version_id

    def claim_pending_dispatches(self, *, tenant_id: str) -> tuple[PendingImportDispatchDTO, ...]:
        return self._claim_dispatches(tenant_id=tenant_id, batch_size=None)

    def claim_due_dispatches(self, *, batch_size: int) -> tuple[PendingImportDispatchDTO, ...]:
        return self._claim_dispatches(tenant_id=None, batch_size=batch_size)

    def _claim_dispatches(
        self, *, tenant_id: str | None, batch_size: int | None
    ) -> tuple[PendingImportDispatchDTO, ...]:
        now = datetime.now(UTC)
        statement = (
            select(ImportDispatchOutboxModel)
            .join(
                CatalogImportModel,
                (CatalogImportModel.id == ImportDispatchOutboxModel.import_id)
                & (CatalogImportModel.tenant_id == ImportDispatchOutboxModel.tenant_id),
            )
            .where(
                or_(
                    and_(
                        ImportDispatchOutboxModel.status == "pending",
                        ImportDispatchOutboxModel.next_attempt_at <= now,
                    ),
                    and_(
                        ImportDispatchOutboxModel.status == "dispatching",
                        ImportDispatchOutboxModel.dispatch_lease_expires_at <= now,
                    ),
                ),
                CatalogImportModel.status == ImportStatus.QUEUED,
                CatalogImportModel.operation_id == ImportDispatchOutboxModel.operation_id,
                CatalogImportModel.correlation_id == ImportDispatchOutboxModel.correlation_id,
            )
            .order_by(ImportDispatchOutboxModel.next_attempt_at, ImportDispatchOutboxModel.created_at)
        )
        if tenant_id is not None:
            statement = statement.where(ImportDispatchOutboxModel.tenant_id == tenant_id)
        if batch_size is not None:
            statement = statement.limit(batch_size)
        records = self._session.scalars(statement).all()
        claimed: list[PendingImportDispatchDTO] = []
        for record in records:
            dispatch_attempt_id = f"dispatch_attempt_{uuid4().hex}"
            updated = self._session.execute(
                update(ImportDispatchOutboxModel)
                .where(
                    ImportDispatchOutboxModel.id == record.id,
                    ImportDispatchOutboxModel.tenant_id == record.tenant_id,
                    or_(
                        and_(
                            ImportDispatchOutboxModel.status == "pending",
                            ImportDispatchOutboxModel.next_attempt_at <= now,
                        ),
                        and_(
                            ImportDispatchOutboxModel.status == "dispatching",
                            ImportDispatchOutboxModel.dispatch_lease_expires_at <= now,
                        ),
                    ),
                )
                .values(
                    status="dispatching",
                    dispatch_attempt_id=dispatch_attempt_id,
                    dispatch_lease_expires_at=now + timedelta(minutes=1),
                )
                .execution_options(synchronize_session=False)
            ).rowcount
            if updated == 1:
                claimed.append(
                    PendingImportDispatchDTO(
                        id=record.id,
                        import_id=record.import_id,
                        tenant_id=record.tenant_id,
                        operation_id=record.operation_id,
                        correlation_id=record.correlation_id,
                        dispatch_attempt_id=dispatch_attempt_id,
                    )
                )
        self._session.flush()
        return tuple(claimed)

    def recover_expired_processing(self, *, batch_size: int) -> int:
        now = datetime.now(UTC)
        records = self._session.scalars(
            select(CatalogImportModel)
            .where(
                CatalogImportModel.status == ImportStatus.PROCESSING,
                CatalogImportModel.processing_lease_expires_at <= now,
            )
            .order_by(CatalogImportModel.processing_lease_expires_at)
            .limit(batch_size)
        ).all()
        recovered_count = 0
        for record in records:
            if record.processing_attempt_count >= 3:
                record.status = ImportStatus.FAILED
                record.processing_attempt_id = None
                record.processing_lease_expires_at = None
                record.updated_at = now
                self._session.add(
                    ImportLifecycleAuditEventModel(
                        id=f"import_audit_{uuid4().hex}",
                        tenant_id=record.tenant_id,
                        import_id=record.id,
                        actor_id="system_recovery",
                        event_type="import_failed",
                        from_status="processing",
                        to_status="failed",
                        message="Import processing did not complete after bounded retries.",
                        created_at=now,
                    )
                )
                recovered_count += 1
                continue

            operation_id = f"operation_{uuid4().hex}"
            record.status = ImportStatus.QUEUED
            record.operation_id = operation_id
            record.processing_attempt_id = None
            record.processing_lease_expires_at = None
            record.updated_at = now
            self._session.add(
                ImportLifecycleAuditEventModel(
                    id=f"import_audit_{uuid4().hex}",
                    tenant_id=record.tenant_id,
                    import_id=record.id,
                    actor_id="system_recovery",
                    event_type="import_processing_requeued",
                    from_status="processing",
                    to_status="queued",
                    message="Expired import processing lease requeued.",
                    created_at=now,
                )
            )
            self._session.add(
                ImportDispatchOutboxModel(
                    id=f"import_outbox_{uuid4().hex}",
                    tenant_id=record.tenant_id,
                    import_id=record.id,
                    operation_id=operation_id,
                    correlation_id=record.correlation_id,
                    event_type="catalog_import_process_requested",
                    status="pending",
                    attempt_count=0,
                    last_error_code=None,
                    dispatch_attempt_id=None,
                    dispatch_lease_expires_at=None,
                    next_attempt_at=now,
                    created_at=now,
                    dispatched_at=None,
                )
            )
            recovered_count += 1
        self._session.flush()
        return recovered_count

    def mark_dispatch_dispatched(self, *, outbox_id: str, tenant_id: str, dispatch_attempt_id: str) -> None:
        transitioned = self._session.execute(
            update(ImportDispatchOutboxModel)
            .where(
                ImportDispatchOutboxModel.id == outbox_id,
                ImportDispatchOutboxModel.tenant_id == tenant_id,
                ImportDispatchOutboxModel.status == "dispatching",
                ImportDispatchOutboxModel.dispatch_attempt_id == dispatch_attempt_id,
            )
            .values(
                status="dispatched",
                dispatched_at=datetime.now(UTC),
                dispatch_attempt_id=None,
                dispatch_lease_expires_at=None,
                last_error_code=None,
            )
            .execution_options(synchronize_session=False)
        ).rowcount
        if transitioned != 1:
            return
        self._session.flush()

    def mark_dispatch_failed(
        self, *, outbox_id: str, tenant_id: str, dispatch_attempt_id: str, error_code: str
    ) -> None:
        record = self._session.scalar(
            select(ImportDispatchOutboxModel)
            .execution_options(populate_existing=True)
            .where(
                ImportDispatchOutboxModel.id == outbox_id,
                ImportDispatchOutboxModel.tenant_id == tenant_id,
                ImportDispatchOutboxModel.status == "dispatching",
                ImportDispatchOutboxModel.dispatch_attempt_id == dispatch_attempt_id,
            )
        )
        if record is None:
            return
        record.attempt_count += 1
        record.status = "pending"
        record.dispatch_attempt_id = None
        record.dispatch_lease_expires_at = None
        record.last_error_code = error_code
        delay_seconds = min(300, 2 ** min(record.attempt_count, 8))
        record.next_attempt_at = datetime.now(UTC) + timedelta(seconds=delay_seconds)
        self._session.flush()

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
        now = datetime.now(UTC)
        stored_import = self._session.get(CatalogImportModel, import_id)
        if stored_import is None or stored_import.tenant_id != tenant_id:
            raise ValueError("Import reservation not found for tenant.")

        stored_import.status = ImportStatus.QUEUED
        stored_import.updated_at = now
        self._session.add(
            ImportArtifactModel(
                id=f"artifact_{uuid4().hex}",
                tenant_id=tenant_id,
                import_id=import_id,
                storage_namespace="commerce-ai-import-artifacts",
                artifact_key=artifact_key,
                provider_version_id=provider_version_id,
                content_type=content_type,
                original_filename=original_filename,
                sha256=sha256,
                byte_size=byte_size,
                created_at=now,
            )
        )
        self._session.add(
            ImportLifecycleAuditEventModel(
                id=f"import_audit_{uuid4().hex}",
                tenant_id=tenant_id,
                import_id=import_id,
                actor_id=actor_id,
                event_type="import_queued",
                from_status="artifact_stored",
                to_status="queued",
                message="Import artifact stored and processing queued.",
                created_at=now,
            )
        )
        self._session.add(
            ImportDispatchOutboxModel(
                id=f"import_outbox_{uuid4().hex}",
                tenant_id=tenant_id,
                import_id=import_id,
                operation_id=operation_id,
                correlation_id=correlation_id,
                event_type="catalog_import_process_requested",
                status="pending",
                attempt_count=0,
                last_error_code=None,
                dispatch_attempt_id=None,
                dispatch_lease_expires_at=None,
                next_attempt_at=now,
                created_at=now,
                dispatched_at=None,
            )
        )


def _to_stored_import_dto(stored_import: CatalogImportModel) -> StoredImportDTO:
    return StoredImportDTO(
        id=stored_import.id,
        tenant_id=stored_import.tenant_id,
        source_id=stored_import.source_id,
        status=ImportStatus(stored_import.status),
        artifact_key=stored_import.artifact_key,
        sha256=stored_import.sha256,
        byte_size=stored_import.byte_size,
        content_type=stored_import.content_type,
        original_filename=stored_import.original_filename,
        operation_id=stored_import.operation_id,
        correlation_id=stored_import.correlation_id,
        accepted_count=stored_import.accepted_count,
        rejected_count=stored_import.rejected_count,
    )


def _to_catalog_source_dto(source: CatalogSourceModel) -> CatalogSourceDTO:
    created_at = source.created_at
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=UTC)
    return CatalogSourceDTO(
        id=source.id,
        tenant_id=source.tenant_id,
        display_name=source.display_name,
        active=source.active,
        created_at=created_at.isoformat(),
    )
