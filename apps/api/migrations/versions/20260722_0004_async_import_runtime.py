"""async import runtime reliability

Revision ID: 20260722_0004
Revises: 20260720_0003
Create Date: 2026-07-22 00:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "20260722_0004"
down_revision: str | None = "20260720_0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "import_dispatch_outbox",
        sa.Column("attempt_count", sa.Integer(), server_default="0", nullable=False),
    )
    op.add_column(
        "import_dispatch_outbox",
        sa.Column("last_error_code", sa.String(length=64), nullable=True),
    )
    op.add_column(
        "import_dispatch_outbox",
        sa.Column(
            "next_attempt_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
    )


def downgrade() -> None:
    op.drop_column("import_dispatch_outbox", "next_attempt_at")
    op.drop_column("import_dispatch_outbox", "last_error_code")
    op.drop_column("import_dispatch_outbox", "attempt_count")
