from __future__ import annotations

from types import TracebackType
from typing import Protocol

from commerce_ai_api.modules.catalog_ingestion.application.dtos import CatalogSourceDisplayDTO


class CatalogSourceDisplayReader(Protocol):
    def get_display_names(self, *, tenant_id: str, source_ids: tuple[str, ...]) -> dict[str, CatalogSourceDisplayDTO]:
        ...


class UnitOfWork(Protocol):
    def __enter__(self) -> "UnitOfWork": ...

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None: ...

    def is_transient_error(self, error: Exception) -> bool: ...
