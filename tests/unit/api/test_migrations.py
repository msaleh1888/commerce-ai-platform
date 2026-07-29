from io import StringIO

from alembic.command import upgrade
from alembic.script import ScriptDirectory

from commerce_ai_api.core.config import Settings
from commerce_ai_api.db.migrations import get_alembic_config, validate_migrations


def test_database_url_is_environment_driven(monkeypatch) -> None:
    expected_url = "postgresql+psycopg://user:pass@db:5432/commerce_ai_test"
    monkeypatch.setenv("COMMERCE_AI_DATABASE_URL", expected_url)

    assert Settings().database_url == expected_url


def test_runtime_service_urls_are_environment_driven(monkeypatch) -> None:
    monkeypatch.setenv("COMMERCE_AI_REDIS_URL", "redis://redis:6379/0")
    monkeypatch.setenv("COMMERCE_AI_QDRANT_URL", "http://qdrant:6333")

    settings = Settings()

    assert settings.redis_url == "redis://redis:6379/0"
    assert settings.qdrant_url == "http://qdrant:6333"


def test_alembic_has_single_current_head() -> None:
    script_directory = ScriptDirectory.from_config(get_alembic_config())

    assert script_directory.get_heads() == ["20260729_0017"]


def test_migrations_validate_without_database_connection() -> None:
    validate_migrations()
def test_supplier_product_browser_index_is_in_migration_sql() -> None:
    output = StringIO()
    config = get_alembic_config()
    config.output_buffer = output

    upgrade(config, "head", sql=True)

    migration_sql = output.getvalue()
    assert "ix_supplier_products_tenant_updated_id" in migration_sql
    assert "ON supplier_products (tenant_id, updated_at DESC, id DESC)" in migration_sql

def test_supplier_product_lexical_fts_index_is_in_migration_sql() -> None:
    output = StringIO()
    config = get_alembic_config()
    config.output_buffer = output

    upgrade(config, "head", sql=True)

    migration_sql = output.getvalue()
    assert "ix_supplier_products_lexical_fts_v1" in migration_sql
    assert "USING gin" in migration_sql
    assert "to_tsvector('simple'" in migration_sql
    assert "setweight(to_tsvector('simple', coalesce(title, '')), 'A')" in migration_sql
    assert "setweight(to_tsvector('simple', coalesce(supplier_sku, '')), 'A')" in migration_sql
    assert "setweight(to_tsvector('simple', coalesce(gtin, '')), 'A')" in migration_sql
    assert "setweight(to_tsvector('simple', coalesce(manufacturer_part_number, '')), 'A')" in migration_sql
    assert "setweight(to_tsvector('simple', coalesce(brand, '')), 'B')" in migration_sql
    assert "setweight(to_tsvector('simple', coalesce(category, '')), 'C')" in migration_sql


def test_supplier_product_filter_indexes_are_in_migration_sql() -> None:
    output = StringIO()
    config = get_alembic_config()
    config.output_buffer = output

    upgrade(config, "head", sql=True)

    migration_sql = output.getvalue()
    assert "ix_supplier_products_brand_filter_v1" in migration_sql
    assert "ix_supplier_products_category_filter_v1" in migration_sql
    assert "ix_supplier_products_currency_price_filter_v1" in migration_sql
    assert "lower(regexp_replace(btrim(brand), '\\s+', ' ', 'g'))" in migration_sql
    assert "lower(regexp_replace(btrim(category), '\\s+', ' ', 'g'))" in migration_sql
    assert "tenant_id, currency, price" in migration_sql
