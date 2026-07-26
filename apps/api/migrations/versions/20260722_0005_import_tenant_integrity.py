"""import tenant and state integrity

Revision ID: 20260722_0005
Revises: 20260722_0004
Create Date: 2026-07-22 00:10:00.000000
"""

from collections.abc import Sequence

from alembic import op


revision: str = "20260722_0005"
down_revision: str | None = "20260722_0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_unique_constraint("uq_catalog_imports_tenant_id", "catalog_imports", ["tenant_id", "id"])
    op.create_check_constraint(
        "ck_catalog_imports_status",
        "catalog_imports",
        "status IN ('created', 'artifact_stored', 'queued', 'processing', 'completed', 'failed', 'partial')",
    )
    op.create_check_constraint(
        "ck_catalog_imports_counts",
        "catalog_imports",
        "accepted_count >= 0 AND rejected_count >= 0",
    )

    child_constraints = (
        ("import_artifacts", "import_artifacts_import_id_fkey", "fk_import_artifacts_tenant_import"),
        (
            "import_lifecycle_audit_events",
            "import_lifecycle_audit_events_import_id_fkey",
            "fk_import_audit_tenant_import",
        ),
        ("import_dispatch_outbox", "import_dispatch_outbox_import_id_fkey", "fk_import_outbox_tenant_import"),
    )
    for table, old_name, new_name in child_constraints:
        op.drop_constraint(old_name, table, type_="foreignkey")
        op.create_foreign_key(
            new_name,
            table,
            "catalog_imports",
            ["tenant_id", "import_id"],
            ["tenant_id", "id"],
            ondelete="CASCADE",
        )

    op.create_foreign_key(
        "fk_supplier_products_tenant_import",
        "supplier_products",
        "catalog_imports",
        ["tenant_id", "import_id"],
        ["tenant_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_check_constraint(
        "ck_import_dispatch_status",
        "import_dispatch_outbox",
        "status IN ('pending', 'dispatched')",
    )
    op.create_check_constraint(
        "ck_import_dispatch_attempt_count",
        "import_dispatch_outbox",
        "attempt_count >= 0",
    )


def downgrade() -> None:
    op.drop_constraint("ck_import_dispatch_attempt_count", "import_dispatch_outbox", type_="check")
    op.drop_constraint("ck_import_dispatch_status", "import_dispatch_outbox", type_="check")
    op.drop_constraint("fk_supplier_products_tenant_import", "supplier_products", type_="foreignkey")

    child_constraints = (
        ("import_artifacts", "fk_import_artifacts_tenant_import"),
        ("import_lifecycle_audit_events", "fk_import_audit_tenant_import"),
        ("import_dispatch_outbox", "fk_import_outbox_tenant_import"),
    )
    for table, constraint_name in child_constraints:
        op.drop_constraint(constraint_name, table, type_="foreignkey")
        op.create_foreign_key(
            f"{table}_import_id_fkey",
            table,
            "catalog_imports",
            ["import_id"],
            ["id"],
            ondelete="CASCADE",
        )

    op.drop_constraint("ck_catalog_imports_counts", "catalog_imports", type_="check")
    op.drop_constraint("ck_catalog_imports_status", "catalog_imports", type_="check")
    op.drop_constraint("uq_catalog_imports_tenant_id", "catalog_imports", type_="unique")
