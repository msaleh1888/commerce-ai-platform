from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class RecordSupplierProductLifecycleEventCommand:
    tenant_id: str
    supplier_product_id: str
    catalog_source_id: str
    prior_status: str | None
    new_status: str
    import_id: str
    source_row_number: int
    operation_id: str
    correlation_id: str
