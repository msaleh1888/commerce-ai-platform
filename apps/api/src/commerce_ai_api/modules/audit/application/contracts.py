from __future__ import annotations

from typing import Protocol

from commerce_ai_api.modules.audit.application.dtos import RecordSupplierProductLifecycleEventCommand


class SupplierProductLifecycleAuditWriter(Protocol):
    def record_supplier_product_lifecycle_change(
        self, command: RecordSupplierProductLifecycleEventCommand
    ) -> None:
        ...
