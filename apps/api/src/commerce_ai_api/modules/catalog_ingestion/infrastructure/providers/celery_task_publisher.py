from __future__ import annotations

from celery import Celery

from commerce_ai_api.core.task_routing import PROCESS_IMPORT_ROUTE


class CeleryImportTaskPublisher:
    """Catalog-ingestion adapter for publishing stable task identifiers only."""

    def __init__(self, *, broker_url: str) -> None:
        self._celery = Celery("commerce_ai_import_dispatch", broker=broker_url)

    def publish_process_import(
        self, *, import_id: str, tenant_id: str, operation_id: str, correlation_id: str
    ) -> None:
        self._celery.send_task(
            PROCESS_IMPORT_ROUTE.task_name,
            queue=PROCESS_IMPORT_ROUTE.queue,
            routing_key=PROCESS_IMPORT_ROUTE.routing_key,
            kwargs={
                "import_id": import_id,
                "tenant_id": tenant_id,
                "operation_id": operation_id,
                "correlation_id": correlation_id,
            },
        )
