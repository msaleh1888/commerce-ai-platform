"""supplier product lexical full text search

Revision ID: 20260726_0015
Revises: 20260723_0008
Create Date: 2026-07-26 00:00:00.000000
"""

from collections.abc import Sequence

from alembic import op


revision: str = "20260726_0015"
down_revision: str | None = "20260723_0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


_LEXICAL_DOCUMENT = """
(
    setweight(to_tsvector('simple', coalesce(title, '')), 'A') ||
    setweight(to_tsvector('simple', coalesce(supplier_sku, '')), 'A') ||
    setweight(to_tsvector('simple', coalesce(gtin, '')), 'A') ||
    setweight(to_tsvector('simple', coalesce(manufacturer_part_number, '')), 'A') ||
    setweight(to_tsvector('simple', coalesce(brand, '')), 'B') ||
    setweight(to_tsvector('simple', coalesce(category, '')), 'C')
)
"""


def upgrade() -> None:
    op.execute(
        f"""
        CREATE INDEX ix_supplier_products_lexical_fts_v1
        ON supplier_products
        USING gin ({_LEXICAL_DOCUMENT});
        """
    )


def downgrade() -> None:
    op.execute("DROP INDEX ix_supplier_products_lexical_fts_v1")
