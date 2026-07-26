from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from threading import Lock

from celery.signals import worker_process_init, worker_process_shutdown
from sqlalchemy.orm import Session

from commerce_ai_api.core.import_wiring import build_process_import
from commerce_ai_api.db.session import DatabaseRuntime
from commerce_ai_api.db.session import SqlAlchemyUnitOfWork
from commerce_ai_api.modules.catalog_ingestion.application.use_cases import DispatchDueImportOutbox, ProcessImport
from commerce_ai_api.modules.catalog_ingestion.infrastructure.persistence.repositories import CatalogImportRepository
from commerce_ai_api.modules.catalog_ingestion.infrastructure.providers.celery_task_publisher import CeleryImportTaskPublisher
from commerce_ai_worker.core.config import get_worker_settings


_worker_database_runtime: DatabaseRuntime | None = None
_worker_runtime_lock = Lock()


def get_worker_database_runtime() -> DatabaseRuntime:
    global _worker_database_runtime
    settings = get_worker_settings()
    with _worker_runtime_lock:
        if _worker_database_runtime is not None and (
            _worker_database_runtime.database_url != settings.database_url
            or _worker_database_runtime.application_name != settings.database_application_name
        ):
            _worker_database_runtime.dispose()
            _worker_database_runtime = None
        if _worker_database_runtime is None:
            _worker_database_runtime = DatabaseRuntime(
                settings.database_url,
                application_name=settings.database_application_name,
                pool_size=settings.database_pool_size,
                max_overflow=settings.database_max_overflow,
                pool_timeout=settings.database_pool_timeout_seconds,
            )
        return _worker_database_runtime


def dispose_worker_database_runtime() -> None:
    global _worker_database_runtime
    with _worker_runtime_lock:
        if _worker_database_runtime is not None:
            _worker_database_runtime.dispose()
            _worker_database_runtime = None


@worker_process_init.connect(weak=False)
def initialize_worker_database_runtime(**_kwargs) -> None:
    dispose_worker_database_runtime()


@worker_process_shutdown.connect(weak=False)
def shutdown_worker_database_runtime(**_kwargs) -> None:
    dispose_worker_database_runtime()


@contextmanager
def worker_db_session() -> Iterator[Session]:
    with get_worker_database_runtime().session() as session:
        yield session


def resolve_process_import_use_case(db_session: Session) -> ProcessImport:
    return build_process_import(db_session)


def resolve_dispatch_due_imports_use_case(db_session: Session) -> DispatchDueImportOutbox:
    settings = get_worker_settings()
    return DispatchDueImportOutbox(
        CatalogImportRepository(db_session),
        CeleryImportTaskPublisher(broker_url=settings.broker_url),
        SqlAlchemyUnitOfWork(db_session),
    )
