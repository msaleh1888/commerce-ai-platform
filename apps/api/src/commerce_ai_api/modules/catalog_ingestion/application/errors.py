from __future__ import annotations


class UnsupportedImportMediaTypeError(Exception):
    """Raised when an upload is outside the approved M3 intake media types."""


class InvalidImportContentError(Exception):
    """Raised when bytes violate the approved M3 intake contract."""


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
