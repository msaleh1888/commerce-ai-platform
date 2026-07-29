from __future__ import annotations

from commerce_ai_api.modules.catalog_ingestion.domain.status import ImportStatus


class UnsupportedImportMediaTypeError(Exception):
    """Raised when an upload is outside the approved M3 intake media types."""


class InvalidImportContentError(Exception):
    """Raised when bytes violate the approved M3 intake contract."""


class DuplicateImportContentError(Exception):
    """Raised when a tenant replays catalog content that already has a durable import."""

    def __init__(self, *, import_id: str, status: ImportStatus) -> None:
        self.import_id = import_id
        self.status = status
        super().__init__(import_id)


class CatalogSourceRequiredError(Exception):
    """Raised when an import command omits the required active source selection."""


class CatalogSourceUnavailableError(Exception):
    """Raised when a source is missing, inactive, or outside the active tenant."""


class ImportProcessingLeaseActiveError(Exception):
    """Raised when another delivery still owns the durable processing lease."""

    def __init__(self, retry_after_seconds: int) -> None:
        super().__init__(retry_after_seconds)
        self.retry_after_seconds = retry_after_seconds

    def __str__(self) -> str:
        return "Import processing is already owned by an active worker lease."


class ImportProcessingTransientError(Exception):
    """Raised when an import can be retried without changing its durable state."""

    def __init__(self, message: str, retry_after_seconds: int = 30) -> None:
        super().__init__(message)
        self.retry_after_seconds = retry_after_seconds
