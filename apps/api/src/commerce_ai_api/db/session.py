"""Database engine, session, and unit-of-work wiring."""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager
from threading import Lock
from typing import Any, Callable

from sqlalchemy import Engine, create_engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker

from commerce_ai_api.core.config import get_settings


class DatabaseRuntime:
    """Own one bounded SQLAlchemy engine for the current OS process."""

    def __init__(
        self,
        database_url: str,
        *,
        application_name: str,
        pool_size: int = 5,
        max_overflow: int = 5,
        pool_timeout: float = 5,
        engine_factory: Callable[..., Engine] = create_engine,
    ) -> None:
        self.database_url = database_url
        self.application_name = application_name
        self.pool_size = pool_size
        self.max_overflow = max_overflow
        self.pool_timeout = pool_timeout
        self._engine_factory = engine_factory
        self._engine: Engine | None = None
        self._session_factory: sessionmaker[Session] | None = None
        self._owner_pid: int | None = None
        self._lock = Lock()

    def _engine_options(self) -> dict[str, Any]:
        options: dict[str, Any] = {"pool_pre_ping": True}
        if self.database_url.startswith("postgresql"):
            options.update(
                pool_size=self.pool_size,
                max_overflow=self.max_overflow,
                pool_timeout=self.pool_timeout,
                connect_args={"application_name": self.application_name},
            )
        return options

    def _ensure_session_factory(self) -> sessionmaker[Session]:
        current_pid = os.getpid()
        with self._lock:
            if self._owner_pid != current_pid:
                self._dispose_unlocked()
            if self._session_factory is None:
                self._engine = self._engine_factory(self.database_url, **self._engine_options())
                self._session_factory = sessionmaker(bind=self._engine, expire_on_commit=False)
                self._owner_pid = current_pid
            return self._session_factory

    @contextmanager
    def session(self) -> Iterator[Session]:
        session_factory = self._ensure_session_factory()
        with session_factory() as session:
            yield session

    @contextmanager
    def connection(self):
        session_factory = self._ensure_session_factory()
        engine = session_factory.kw["bind"]
        with engine.connect() as connection:
            yield connection

    def _dispose_unlocked(self) -> None:
        if self._engine is not None:
            self._engine.dispose()
        self._engine = None
        self._session_factory = None
        self._owner_pid = None

    def dispose(self) -> None:
        with self._lock:
            self._dispose_unlocked()


_api_database_runtime: DatabaseRuntime | None = None
_api_runtime_lock = Lock()


def get_database_runtime() -> DatabaseRuntime:
    global _api_database_runtime
    settings = get_settings()
    with _api_runtime_lock:
        if _api_database_runtime is None:
            _api_database_runtime = DatabaseRuntime(
                settings.database_url,
                application_name=settings.database_application_name,
                pool_size=settings.database_pool_size,
                max_overflow=settings.database_max_overflow,
                pool_timeout=settings.database_pool_timeout_seconds,
            )
        return _api_database_runtime


def dispose_database_runtime() -> None:
    global _api_database_runtime
    with _api_runtime_lock:
        if _api_database_runtime is not None:
            _api_database_runtime.dispose()
            _api_database_runtime = None


def create_database_engine(database_url: str | None = None):
    return create_engine(database_url or get_settings().database_url)


def create_session_factory(database_url: str | None = None) -> sessionmaker[Session]:
    return sessionmaker(bind=create_database_engine(database_url), expire_on_commit=False)


@contextmanager
def database_session(database_url: str | None = None) -> Iterator[Session]:
    if database_url is None:
        with get_database_runtime().session() as session:
            yield session
        return

    runtime = DatabaseRuntime(database_url, application_name="commerce-ai-command")
    try:
        with runtime.session() as session:
            yield session
    finally:
        runtime.dispose()


class SqlAlchemyUnitOfWork:
    def __init__(self, session: Session) -> None:
        self.session = session

    def __enter__(self) -> "SqlAlchemyUnitOfWork":
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        if exc_type is None:
            self.session.commit()
        else:
            self.session.rollback()

    @staticmethod
    def is_transient_error(error: Exception) -> bool:
        return isinstance(error, OperationalError)
