"""claim import outbox dispatch attempts

Revision ID: 20260723_0008
Revises: 20260723_0007
Create Date: 2026-07-23 10:15:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "20260723_0008"
down_revision: str | None = "20260723_0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_constraint("ck_import_dispatch_status", "import_dispatch_outbox", type_="check")
    op.add_column("import_dispatch_outbox", sa.Column("dispatch_attempt_id", sa.String(length=64), nullable=True))
    op.add_column("import_dispatch_outbox", sa.Column("dispatch_lease_expires_at", sa.DateTime(timezone=True), nullable=True))
    op.create_check_constraint(
        "ck_import_dispatch_status",
        "import_dispatch_outbox",
        "status IN ('pending', 'dispatching', 'dispatched')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_import_dispatch_status", "import_dispatch_outbox", type_="check")
    op.drop_column("import_dispatch_outbox", "dispatch_lease_expires_at")
    op.drop_column("import_dispatch_outbox", "dispatch_attempt_id")
    op.create_check_constraint(
        "ck_import_dispatch_status",
        "import_dispatch_outbox",
        "status IN ('pending', 'dispatched')",
    )
