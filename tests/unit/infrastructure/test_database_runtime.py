from __future__ import annotations

from sqlalchemy import Engine, create_engine

from commerce_ai_api.db.session import DatabaseRuntime


def test_database_runtime_reuses_one_engine_until_disposed() -> None:
    created_engines: list[Engine] = []

    def engine_factory(database_url: str, **options) -> Engine:
        engine = create_engine(database_url, **options)
        created_engines.append(engine)
        return engine

    runtime = DatabaseRuntime(
        "sqlite+pysqlite://",
        application_name="database-runtime-test",
        engine_factory=engine_factory,
    )

    with runtime.session() as first_session:
        first_bind = first_session.get_bind()
    with runtime.session() as second_session:
        second_bind = second_session.get_bind()

    assert first_bind is second_bind
    assert len(created_engines) == 1

    runtime.dispose()

    with runtime.session() as third_session:
        third_bind = third_session.get_bind()

    assert third_bind is not first_bind
    assert len(created_engines) == 2
