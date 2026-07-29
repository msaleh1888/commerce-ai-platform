from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4
import importlib.util
import os

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection


_NOW = datetime(2026, 7, 29, 12, 0, tzinfo=UTC)
_MIGRATION_PATH = (
    Path(__file__).resolve().parents[3]
    / "apps"
    / "api"
    / "migrations"
    / "versions"
    / "20260729_0017_catalog_sources_lifecycle_identity.py"
)


@contextmanager
def _postgres_connection() -> Iterator[Connection]:
    database_url = os.environ.get("COMMERCE_AI_TEST_DATABASE_URL")
    if database_url is None:
        pytest.skip("COMMERCE_AI_TEST_DATABASE_URL is required for PostgreSQL migration tests.")
    schema_name = f"migration_0017_test_{uuid4().hex}"
    engine = create_engine(database_url)
    connection = engine.connect()
    try:
        connection.execute(text(f'CREATE SCHEMA "{schema_name}"'))
        connection.execute(text(f'SET search_path TO "{schema_name}"'))
        connection.commit()
        yield connection
    finally:
        connection.execute(text("ROLLBACK"))
        connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema_name}" CASCADE'))
        connection.commit()
        connection.close()
        engine.dispose()


def _load_migration():
    spec = importlib.util.spec_from_file_location("migration_20260729_0017", _MIGRATION_PATH)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _run_revision(connection: Connection, direction: str) -> None:
    migration = _load_migration()
    migration.context.is_offline_mode = lambda: False
    migration_context = MigrationContext.configure(connection)
    with Operations.context(migration_context):
        getattr(migration, direction)()
    connection.commit()


def _create_legacy_schema(connection: Connection) -> None:
    connection.execute(
        text(
            """
            CREATE TABLE tenants (
                id varchar(64) PRIMARY KEY,
                name varchar(256) NOT NULL,
                slug varchar(256) NOT NULL,
                created_at timestamptz NOT NULL
            );
            CREATE TABLE catalog_imports (
                id varchar(64) NOT NULL,
                tenant_id varchar(64) NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
                source_id varchar(64) NOT NULL,
                original_filename varchar(256) NOT NULL,
                content_type varchar(128) NOT NULL,
                artifact_key varchar(512) NOT NULL,
                sha256 varchar(64) NOT NULL,
                byte_size integer NOT NULL,
                accepted_count integer NOT NULL,
                rejected_count integer NOT NULL,
                status varchar(32) NOT NULL,
                operation_id varchar(64) NOT NULL,
                correlation_id varchar(64) NOT NULL,
                created_at timestamptz NOT NULL,
                updated_at timestamptz NOT NULL,
                PRIMARY KEY (id),
                CONSTRAINT uq_catalog_imports_tenant_id UNIQUE (tenant_id, id),
                CONSTRAINT uq_catalog_imports_tenant_sha256 UNIQUE (tenant_id, sha256)
            );
            CREATE TABLE supplier_products (
                id varchar(64) PRIMARY KEY,
                tenant_id varchar(64) NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
                import_id varchar(64) NOT NULL,
                source_row_number integer NOT NULL,
                supplier_sku varchar(256) NOT NULL,
                title text NOT NULL,
                brand varchar(256),
                category varchar(256),
                price numeric(12, 2) NOT NULL,
                currency varchar(3) NOT NULL,
                gtin varchar(64),
                manufacturer_part_number varchar(256),
                raw_source json NOT NULL,
                provenance json NOT NULL,
                created_at timestamptz NOT NULL,
                updated_at timestamptz NOT NULL,
                CONSTRAINT uq_supplier_products_import_row UNIQUE (tenant_id, import_id, source_row_number),
                CONSTRAINT fk_supplier_products_tenant_import FOREIGN KEY (tenant_id, import_id)
                    REFERENCES catalog_imports(tenant_id, id) ON DELETE RESTRICT
            );
            """
        )
    )


def _seed_duplicate_legacy_products(connection: Connection) -> None:
    connection.execute(
        text(
            """
            INSERT INTO tenants (id, name, slug, created_at)
            VALUES ('tenant_northstar', 'Northstar', 'northstar', :now);
            """
        ),
        {"now": _NOW},
    )
    connection.execute(
        text(
            """
            INSERT INTO catalog_imports (
                id, tenant_id, source_id, original_filename, content_type, artifact_key, sha256,
                byte_size, accepted_count, rejected_count, status, operation_id, correlation_id,
                created_at, updated_at
            )
            VALUES
              ('import_old', 'tenant_northstar', 'browser_upload', 'old.csv', 'text/csv', 'old.csv', repeat('a', 64),
               10, 1, 0, 'completed', 'operation_old', 'correlation_old', :now, :now),
              ('import_new', 'tenant_northstar', 'browser_upload', 'new.csv', 'text/csv', 'new.csv', repeat('b', 64),
               10, 1, 0, 'completed', 'operation_new', 'correlation_new', :now, :now);
            """
        ),
        {"now": _NOW},
    )
    connection.execute(
        text(
            """
            INSERT INTO supplier_products (
                id, tenant_id, import_id, source_row_number, supplier_sku, title, brand, category,
                price, currency, gtin, manufacturer_part_number, raw_source, provenance, created_at, updated_at
            )
            VALUES
              ('product_old', 'tenant_northstar', 'import_old', 1, ' STRASSE   Shoe ', 'Old Shoe', 'Northstar', 'Footwear',
               10.00, 'USD', NULL, NULL, :raw_old, :provenance, :now - interval '1 hour', :now - interval '1 hour'),
              ('product_new', 'tenant_northstar', 'import_new', 1, 'strasse shoe', 'New Shoe', 'Northstar', 'Footwear',
               12.00, 'USD', NULL, NULL, :raw_new, :provenance, :now, :now);
            """
        ),
        {"now": _NOW, "raw_old": '{"supplier_sku":" STRASSE   Shoe "}', "raw_new": '{"supplier_sku":"strasse shoe"}', "provenance": '{"sourceRowNumber":1}'},
    )
    connection.commit()


def test_catalog_source_lifecycle_migration_consolidates_duplicates_and_downgrade_preserves_evidence() -> None:
    with _postgres_connection() as connection:
        _create_legacy_schema(connection)
        _seed_duplicate_legacy_products(connection)

        _run_revision(connection, "upgrade")

        products = connection.execute(
            text(
                """
                SELECT id, catalog_source_id, normalized_supplier_sku, title
                FROM supplier_products
                ORDER BY id
                """
            )
        ).mappings().all()
        assert [row["id"] for row in products] == ["product_new"]
        assert products[0]["normalized_supplier_sku"] == "strasse shoe"
        assert products[0]["catalog_source_id"].startswith("catalog_source_legacy_")
        observations = connection.execute(
            text(
                """
                SELECT supplier_product_id, supplier_sku, normalized_supplier_sku, import_id
                FROM supplier_product_observations
                ORDER BY import_id
                """
            )
        ).mappings().all()
        assert [row["import_id"] for row in observations] == ["import_new", "import_old"]
        assert {row["supplier_product_id"] for row in observations} == {"product_new"}
        assert {row["normalized_supplier_sku"] for row in observations} == {"strasse shoe"}
        dangling_observations = connection.execute(
            text(
                """
                SELECT count(*)
                FROM supplier_product_observations o
                LEFT JOIN supplier_products sp
                  ON sp.tenant_id = o.tenant_id
                 AND sp.id = o.supplier_product_id
                 AND sp.catalog_source_id = o.catalog_source_id
                WHERE sp.id IS NULL
                """
            )
        ).scalar_one()
        assert dangling_observations == 0

        _run_revision(connection, "downgrade")

        downgraded = connection.execute(
            text(
                """
                SELECT import_id, source_row_number, supplier_sku, title
                FROM supplier_products
                ORDER BY import_id
                """
            )
        ).mappings().all()
        assert [(row["import_id"], row["supplier_sku"], row["title"]) for row in downgraded] == [
            ("import_new", "strasse shoe", "New Shoe"),
            ("import_old", " STRASSE   Shoe ", "Old Shoe"),
        ]
        assert connection.execute(text("SELECT to_regclass('supplier_product_observations')")).scalar_one() is None
