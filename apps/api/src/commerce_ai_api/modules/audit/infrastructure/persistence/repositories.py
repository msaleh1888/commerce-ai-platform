from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from commerce_ai_api.modules.audit.application.dtos import RecordSupplierProductLifecycleEventCommand
from commerce_ai_api.modules.audit.infrastructure.persistence.models import SupplierProductLifecycleAuditEventModel


class SupplierProductLifecycleAuditRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def record_supplier_product_lifecycle_change(
        self, command: RecordSupplierProductLifecycleEventCommand
    ) -> None:
        prior = command.prior_status or "none"
        event_key = (
            f"{command.supplier_product_id}:{command.import_id}:"
            f"{command.source_row_number}:{prior}:{command.new_status}"
        )
        existing = self._session.scalar(
            select(SupplierProductLifecycleAuditEventModel.id).where(
                SupplierProductLifecycleAuditEventModel.tenant_id == command.tenant_id,
                SupplierProductLifecycleAuditEventModel.event_key == event_key,
            )
        )
        if existing is not None:
            return
        self._session.add(
            SupplierProductLifecycleAuditEventModel(
                id=f"supplier_lifecycle_audit_{uuid4().hex}",
                tenant_id=command.tenant_id,
                supplier_product_id=command.supplier_product_id,
                catalog_source_id=command.catalog_source_id,
                prior_status=command.prior_status,
                new_status=command.new_status,
                import_id=command.import_id,
                source_row_number=command.source_row_number,
                operation_id=command.operation_id,
                correlation_id=command.correlation_id,
                event_key=event_key,
                created_at=datetime.now(UTC),
            )
        )
