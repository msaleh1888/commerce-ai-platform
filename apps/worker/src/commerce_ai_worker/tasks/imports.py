from __future__ import annotations

from commerce_ai_api.core.task_routing import DISPATCH_DUE_IMPORTS_ROUTE, PROCESS_IMPORT_ROUTE
from commerce_ai_api.modules.catalog_ingestion.application.dtos import ProcessImportCommand
from commerce_ai_api.modules.catalog_ingestion.application.errors import (
    ImportProcessingLeaseActiveError,
    ImportProcessingTransientError,
)
from commerce_ai_worker.celery_app import celery_app
from commerce_ai_worker.core.import_wiring import (
    resolve_dispatch_due_imports_use_case,
    resolve_process_import_use_case,
    worker_db_session,
)


@celery_app.task(name=DISPATCH_DUE_IMPORTS_ROUTE.task_name)
def dispatch_due_imports() -> dict[str, int]:
    with worker_db_session() as session:
        result = resolve_dispatch_due_imports_use_case(session).execute()
    return {
        "dispatchedCount": result.dispatched_count,
        "pendingCount": result.pending_count,
    }


@celery_app.task(
    bind=True,
    name=PROCESS_IMPORT_ROUTE.task_name,
    acks_late=True,
    reject_on_worker_lost=True,
    max_retries=3,
)
def process_import(
    self,
    *,
    import_id: str,
    tenant_id: str,
    operation_id: str,
    correlation_id: str,
) -> dict[str, str | int]:
    command = ProcessImportCommand(
        import_id=import_id,
        tenant_id=tenant_id,
        operation_id=operation_id,
        correlation_id=correlation_id,
    )
    try:
        with worker_db_session() as session:
            result = resolve_process_import_use_case(session).execute(command)
    except (ImportProcessingLeaseActiveError, ImportProcessingTransientError) as exc:
        raise self.retry(exc=exc, countdown=exc.retry_after_seconds) from exc

    return {
        "importId": result.import_id,
        "tenantId": result.tenant_id,
        "status": result.status,
        "acceptedCount": result.accepted_count,
    }
