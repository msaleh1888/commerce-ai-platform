from __future__ import annotations

from enum import StrEnum


class ImportStatus(StrEnum):
    CREATED = "created"
    ARTIFACT_STORED = "artifact_stored"
    QUEUED = "queued"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"
    PARTIAL = "partial"


TERMINAL_IMPORT_STATUSES = frozenset(
    {ImportStatus.COMPLETED, ImportStatus.FAILED, ImportStatus.PARTIAL}
)
