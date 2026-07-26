from __future__ import annotations

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from commerce_ai_api.core.import_wiring import build_create_import
from commerce_ai_api.modules.catalog_ingestion.infrastructure.providers.memory_artifact_storage import (
    InMemoryImportArtifactStorage,
)


class RecordingPublisher:
    def publish_process_import(
        self,
        *,
        import_id: str,
        tenant_id: str,
        operation_id: str,
        correlation_id: str,
    ) -> None:
        raise AssertionError("The publisher is not called while dependencies are composed.")


def test_create_import_wiring_accepts_explicit_external_adapters() -> None:
    session = Session(create_engine("sqlite+pysqlite://"))
    storage = InMemoryImportArtifactStorage()
    publisher = RecordingPublisher()

    use_case = build_create_import(
        session,
        artifact_storage=storage,
        task_publisher=publisher,
    )

    assert use_case._artifact_storage is storage
    assert use_case._outbox_dispatcher._publisher is publisher
