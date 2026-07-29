"""supplier product lexical search filters

Revision ID: 20260728_0016
Revises: 20260726_0015
Create Date: 2026-07-28 00:00:00.000000
"""

from collections.abc import Sequence

from alembic import op


revision: str = "20260728_0016"
down_revision: str | None = "20260726_0015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


_NORMALIZED_BRAND = "lower(regexp_replace(btrim(brand), '\\s+', ' ', 'g'))"
_NORMALIZED_CATEGORY = "lower(regexp_replace(btrim(category), '\\s+', ' ', 'g'))"


def upgrade() -> None:
    op.execute(
        f"""
        CREATE INDEX ix_supplier_products_brand_filter_v1
        ON supplier_products (tenant_id, {_NORMALIZED_BRAND})
        WHERE brand IS NOT NULL AND btrim(brand) <> '';
        """
    )
    op.execute(
        f"""
        CREATE INDEX ix_supplier_products_category_filter_v1
        ON supplier_products (tenant_id, {_NORMALIZED_CATEGORY})
        WHERE category IS NOT NULL AND btrim(category) <> '';
        """
    )
    op.execute(
        """
        CREATE INDEX ix_supplier_products_currency_price_filter_v1
        ON supplier_products (tenant_id, currency, price);
        """
    )


def downgrade() -> None:
    op.execute("DROP INDEX ix_supplier_products_currency_price_filter_v1")
    op.execute("DROP INDEX ix_supplier_products_category_filter_v1")
    op.execute("DROP INDEX ix_supplier_products_brand_filter_v1")
