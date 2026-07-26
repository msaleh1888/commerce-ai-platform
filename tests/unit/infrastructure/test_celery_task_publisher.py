from __future__ import annotations

from commerce_ai_api.core.task_routing import PROCESS_IMPORT_ROUTE
from commerce_ai_api.modules.catalog_ingestion.infrastructure.providers.celery_task_publisher import (
    CeleryImportTaskPublisher,
)


class RecordingCelery:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []

    def send_task(self, task_name: str, **options) -> None:
        self.calls.append((task_name, options))


def test_process_import_publish_uses_the_canonical_route_explicitly() -> None:
    publisher = CeleryImportTaskPublisher(broker_url="redis://example.test/0")
    celery = RecordingCelery()
    publisher._celery = celery

    publisher.publish_process_import(
        import_id="import_1",
        tenant_id="tenant_1",
        operation_id="operation_1",
        correlation_id="correlation_1",
    )

    assert celery.calls == [
        (
            PROCESS_IMPORT_ROUTE.task_name,
            {
                "queue": PROCESS_IMPORT_ROUTE.queue,
                "routing_key": PROCESS_IMPORT_ROUTE.routing_key,
                "kwargs": {
                    "import_id": "import_1",
                    "tenant_id": "tenant_1",
                    "operation_id": "operation_1",
                    "correlation_id": "correlation_1",
                },
            },
        )
    ]
