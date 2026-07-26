"""import processing lease

Revision ID: 20260722_0006
Revises: 20260722_0005
Create Date: 2026-07-22 00:20:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "20260722_0006"
down_revision: str | None = "20260722_0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "catalog_imports",
        sa.Column("processing_attempt_count", sa.Integer(), server_default="0", nullable=False),
    )
    op.add_column(
        "catalog_imports",
        sa.Column("processing_lease_expires_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_check_constraint(
        "ck_catalog_imports_processing_attempt_count",
        "catalog_imports",
        "processing_attempt_count >= 0",
    )
    op.execute(
        "UPDATE catalog_imports SET processing_lease_expires_at = CURRENT_TIMESTAMP "
        "WHERE status = 'processing' AND processing_lease_expires_at IS NULL"
    )


def downgrade() -> None:
    op.drop_constraint("ck_catalog_imports_processing_attempt_count", "catalog_imports", type_="check")
    op.drop_column("catalog_imports", "processing_lease_expires_at")
    op.drop_column("catalog_imports", "processing_attempt_count")
