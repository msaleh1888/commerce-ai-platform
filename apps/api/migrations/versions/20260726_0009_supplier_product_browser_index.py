"""supplier product browser keyset index

Revision ID: 20260726_0009
Revises: 20260723_0008
Create Date: 2026-07-26 00:00:00.000000
"""

from collections.abc import Sequence

from alembic import op


revision: str = "20260726_0009"
down_revision: str | None = "20260723_0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        """
        CREATE INDEX ix_supplier_products_tenant_updated_id
        ON supplier_products (tenant_id, updated_at DESC, id DESC)
        """
    )


def downgrade() -> None:
    op.execute("DROP INDEX ix_supplier_products_tenant_updated_id")
