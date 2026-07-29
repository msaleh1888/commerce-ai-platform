"""catalog sources and lifecycle identity

Revision ID: 20260729_0017
Revises: 20260728_0016
Create Date: 2026-07-29 00:00:00.000000
"""

import re
from collections import defaultdict
from collections.abc import Sequence

from alembic import context, op
import sqlalchemy as sa


revision: str = "20260729_0017"
down_revision: str | None = "20260728_0016"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_WHITESPACE_PATTERN = re.compile(r"\s+")


def _normalize_supplier_sku(value: str | None) -> str:
    normalized = _WHITESPACE_PATTERN.sub(" ", (value or "").strip()).casefold()
    if not normalized:
        raise ValueError("supplier_products.supplier_sku cannot be blank during M4 source lifecycle migration")
    return normalized


def _backfill_supplier_product_identity() -> None:
    if context.is_offline_mode():
        op.execute(
            """
            UPDATE supplier_products sp
            SET catalog_source_id = ci.source_id,
                normalized_supplier_sku = lower(regexp_replace(btrim(sp.supplier_sku), '\\s+', ' ', 'g')),
                lifecycle_status = 'unknown'
            FROM catalog_imports ci
            WHERE sp.tenant_id = ci.tenant_id
              AND sp.import_id = ci.id;
            """
        )
        return

    connection = op.get_bind()
    rows = connection.execute(
        sa.text(
            """
            SELECT sp.id, sp.tenant_id, sp.supplier_sku, ci.source_id
            FROM supplier_products sp
            JOIN catalog_imports ci
              ON ci.tenant_id = sp.tenant_id
             AND ci.id = sp.import_id
            ORDER BY sp.tenant_id, sp.id
            """
        )
    ).mappings()
    for row in rows:
        connection.execute(
            sa.text(
                """
                UPDATE supplier_products
                SET catalog_source_id = :source_id,
                    normalized_supplier_sku = :normalized_supplier_sku,
                    lifecycle_status = 'unknown'
                WHERE tenant_id = :tenant_id
                  AND id = :product_id
                """
            ),
            {
                "source_id": row["source_id"],
                "normalized_supplier_sku": _normalize_supplier_sku(row["supplier_sku"]),
                "tenant_id": row["tenant_id"],
                "product_id": row["id"],
            },
        )


def _consolidate_legacy_supplier_products() -> None:
    if context.is_offline_mode():
        return

    connection = op.get_bind()
    rows = connection.execute(
        sa.text(
            """
            SELECT id, tenant_id, catalog_source_id, normalized_supplier_sku, updated_at
            FROM supplier_products
            ORDER BY tenant_id, catalog_source_id, normalized_supplier_sku, updated_at DESC, id DESC
            """
        )
    ).mappings().all()
    groups: dict[tuple[str, str, str], list[dict[str, object]]] = defaultdict(list)
    for row in rows:
        groups[(row["tenant_id"], row["catalog_source_id"], row["normalized_supplier_sku"])].append(dict(row))
    for group_rows in groups.values():
        if len(group_rows) <= 1:
            continue
        winner = group_rows[0]
        redundant_ids = [row["id"] for row in group_rows[1:]]
        connection.execute(
            sa.text(
                """
                UPDATE supplier_product_observations
                SET supplier_product_id = :winner_id
                WHERE tenant_id = :tenant_id
                  AND catalog_source_id = :catalog_source_id
                  AND supplier_product_id = ANY(:redundant_ids)
                """
            ),
            {
                "winner_id": winner["id"],
                "tenant_id": winner["tenant_id"],
                "catalog_source_id": winner["catalog_source_id"],
                "redundant_ids": redundant_ids,
            },
        )
        connection.execute(
            sa.text(
                """
                DELETE FROM supplier_products
                WHERE tenant_id = :tenant_id
                  AND id = ANY(:redundant_ids)
                """
            ),
            {"tenant_id": winner["tenant_id"], "redundant_ids": redundant_ids},
        )


def upgrade() -> None:
    op.create_table(
        "catalog_sources",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("tenant_id", sa.String(length=64), nullable=False),
        sa.Column("normalized_display_name", sa.String(length=256), nullable=False),
        sa.Column("display_name", sa.String(length=256), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_by_actor_id", sa.String(length=64), nullable=False),
        sa.Column("create_operation_id", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_catalog_sources_tenant", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_catalog_sources_tenant_id"),
        sa.UniqueConstraint("tenant_id", "normalized_display_name", name="uq_catalog_sources_tenant_normalized_name"),
        sa.UniqueConstraint("tenant_id", "create_operation_id", name="uq_catalog_sources_tenant_operation"),
    )
    op.create_index("ix_catalog_sources_tenant_active", "catalog_sources", ["tenant_id", "active"])
    op.execute(
        """
        INSERT INTO catalog_sources (
            id,
            tenant_id,
            normalized_display_name,
            display_name,
            active,
            created_by_actor_id,
            create_operation_id,
            created_at
        )
        SELECT
            'catalog_source_legacy_' || md5(tenant_id),
            tenant_id,
            'browser upload',
            'Browser Upload',
            TRUE,
            'system_migration',
            'migration_20260729_0017_' || tenant_id,
            MIN(created_at)
        FROM catalog_imports
        WHERE source_id = 'browser_upload'
        GROUP BY tenant_id
        ON CONFLICT (tenant_id, normalized_display_name) DO NOTHING;
        """
    )
    op.execute(
        """
        UPDATE catalog_imports
        SET source_id = 'catalog_source_legacy_' || md5(tenant_id)
        WHERE source_id = 'browser_upload';
        """
    )
    op.drop_constraint("uq_catalog_imports_tenant_sha256", "catalog_imports", type_="unique")
    op.create_unique_constraint(
        "uq_catalog_imports_tenant_source_sha256",
        "catalog_imports",
        ["tenant_id", "source_id", "sha256"],
    )
    op.create_foreign_key(
        "fk_catalog_imports_tenant_catalog_source",
        "catalog_imports",
        "catalog_sources",
        ["tenant_id", "source_id"],
        ["tenant_id", "id"],
        ondelete="RESTRICT",
    )
    op.add_column("supplier_products", sa.Column("catalog_source_id", sa.String(length=64), nullable=True))
    op.add_column("supplier_products", sa.Column("normalized_supplier_sku", sa.String(length=256), nullable=True))
    op.add_column(
        "supplier_products",
        sa.Column("lifecycle_status", sa.String(length=32), nullable=False, server_default="unknown"),
    )
    _backfill_supplier_product_identity()
    op.create_check_constraint(
        "ck_supplier_products_lifecycle_status",
        "supplier_products",
        "lifecycle_status IN ('active', 'inactive', 'unknown')",
    )
    op.create_unique_constraint("uq_supplier_products_tenant_id", "supplier_products", ["tenant_id", "id"])
    op.create_unique_constraint(
        "uq_supplier_products_tenant_id_source",
        "supplier_products",
        ["tenant_id", "id", "catalog_source_id"],
    )
    op.create_foreign_key(
        "fk_supplier_products_tenant_catalog_source",
        "supplier_products",
        "catalog_sources",
        ["tenant_id", "catalog_source_id"],
        ["tenant_id", "id"],
        ondelete="RESTRICT",
    )
    op.create_table(
        "supplier_product_observations",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("tenant_id", sa.String(length=64), nullable=False),
        sa.Column("supplier_product_id", sa.String(length=64), nullable=False),
        sa.Column("catalog_source_id", sa.String(length=64), nullable=False),
        sa.Column("import_id", sa.String(length=64), nullable=False),
        sa.Column("source_row_number", sa.Integer(), nullable=False),
        sa.Column("supplier_sku", sa.String(length=256), nullable=False),
        sa.Column("normalized_supplier_sku", sa.String(length=256), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("brand", sa.String(length=256), nullable=True),
        sa.Column("category", sa.String(length=256), nullable=True),
        sa.Column("price", sa.Numeric(12, 2), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("gtin", sa.String(length=64), nullable=True),
        sa.Column("manufacturer_part_number", sa.String(length=256), nullable=True),
        sa.Column("lifecycle_status", sa.String(length=32), nullable=False),
        sa.Column("raw_source", sa.JSON(), nullable=False),
        sa.Column("provenance", sa.JSON(), nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "import_id"],
            ["catalog_imports.tenant_id", "catalog_imports.id"],
            name="fk_supplier_product_observations_tenant_import",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "supplier_product_id"],
            ["supplier_products.tenant_id", "supplier_products.id"],
            name="fk_supplier_product_observations_tenant_product",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "catalog_source_id"],
            ["catalog_sources.tenant_id", "catalog_sources.id"],
            name="fk_supplier_product_observations_tenant_source",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "supplier_product_id", "catalog_source_id"],
            ["supplier_products.tenant_id", "supplier_products.id", "supplier_products.catalog_source_id"],
            name="fk_supplier_product_observations_tenant_product_source",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "import_id", "source_row_number", name="uq_supplier_product_observations_import_row"),
    )
    op.execute(
        """
        INSERT INTO supplier_product_observations (
            id,
            tenant_id,
            supplier_product_id,
            catalog_source_id,
            import_id,
            source_row_number,
            supplier_sku,
            normalized_supplier_sku,
            title,
            brand,
            category,
            price,
            currency,
            gtin,
            manufacturer_part_number,
            lifecycle_status,
            raw_source,
            provenance,
            observed_at
        )
        SELECT
            'supplier_product_observation_' || md5(sp.tenant_id || ':' || sp.import_id || ':' || sp.source_row_number::text),
            sp.tenant_id,
            sp.id,
            sp.catalog_source_id,
            sp.import_id,
            sp.source_row_number,
            sp.supplier_sku,
            sp.normalized_supplier_sku,
            sp.title,
            sp.brand,
            sp.category,
            sp.price,
            sp.currency,
            sp.gtin,
            sp.manufacturer_part_number,
            sp.lifecycle_status,
            sp.raw_source,
            sp.provenance,
            sp.updated_at
        FROM supplier_products sp;
        """
    )
    _consolidate_legacy_supplier_products()
    op.drop_constraint("uq_supplier_products_import_row", "supplier_products", type_="unique")
    op.alter_column("supplier_products", "catalog_source_id", nullable=False)
    op.alter_column("supplier_products", "normalized_supplier_sku", nullable=False)
    op.create_unique_constraint(
        "uq_supplier_products_stable_source_sku",
        "supplier_products",
        ["tenant_id", "catalog_source_id", "normalized_supplier_sku"],
    )
    op.create_table(
        "import_row_outcomes",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("tenant_id", sa.String(length=64), nullable=False),
        sa.Column("import_id", sa.String(length=64), nullable=False),
        sa.Column("source_row_number", sa.Integer(), nullable=False),
        sa.Column("outcome", sa.String(length=16), nullable=False),
        sa.Column("reason_code", sa.String(length=64), nullable=True),
        sa.Column("evidence_reference", sa.String(length=128), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_import_row_outcomes_tenant", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "import_id"],
            ["catalog_imports.tenant_id", "catalog_imports.id"],
            name="fk_import_row_outcomes_tenant_import",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint("outcome IN ('accepted', 'rejected')", name="ck_import_row_outcomes_outcome"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "import_id", "source_row_number", name="uq_import_row_outcomes_import_row"),
    )
    op.create_table(
        "supplier_product_lifecycle_audit_events",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("tenant_id", sa.String(length=64), nullable=False),
        sa.Column("supplier_product_id", sa.String(length=64), nullable=False),
        sa.Column("catalog_source_id", sa.String(length=64), nullable=False),
        sa.Column("prior_status", sa.String(length=32), nullable=True),
        sa.Column("new_status", sa.String(length=32), nullable=False),
        sa.Column("import_id", sa.String(length=64), nullable=False),
        sa.Column("source_row_number", sa.Integer(), nullable=False),
        sa.Column("operation_id", sa.String(length=64), nullable=False),
        sa.Column("correlation_id", sa.String(length=64), nullable=False),
        sa.Column("event_key", sa.String(length=256), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], name="fk_supplier_product_lifecycle_audit_tenant", ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "catalog_source_id"],
            ["catalog_sources.tenant_id", "catalog_sources.id"],
            name="fk_supplier_product_lifecycle_audit_tenant_source",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "supplier_product_id", "catalog_source_id"],
            ["supplier_products.tenant_id", "supplier_products.id", "supplier_products.catalog_source_id"],
            name="fk_supplier_product_lifecycle_audit_tenant_product_source",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "import_id"],
            ["catalog_imports.tenant_id", "catalog_imports.id"],
            name="fk_supplier_product_lifecycle_audit_tenant_import",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "event_key", name="uq_supplier_product_lifecycle_audit_event_key"),
    )


def downgrade() -> None:
    op.drop_table("supplier_product_lifecycle_audit_events")
    op.drop_table("import_row_outcomes")
    op.drop_constraint("uq_supplier_products_stable_source_sku", "supplier_products", type_="unique")
    op.execute(
        """
        INSERT INTO supplier_products (
            id,
            tenant_id,
            catalog_source_id,
            normalized_supplier_sku,
            lifecycle_status,
            import_id,
            source_row_number,
            supplier_sku,
            title,
            brand,
            category,
            price,
            currency,
            gtin,
            manufacturer_part_number,
            raw_source,
            provenance,
            created_at,
            updated_at
        )
        SELECT
            'supplier_product_legacy_' || md5(o.tenant_id || ':' || o.import_id || ':' || o.source_row_number::text),
            o.tenant_id,
            o.catalog_source_id,
            o.normalized_supplier_sku,
            o.lifecycle_status,
            o.import_id,
            o.source_row_number,
            o.supplier_sku,
            o.title,
            o.brand,
            o.category,
            o.price,
            o.currency,
            o.gtin,
            o.manufacturer_part_number,
            o.raw_source,
            o.provenance,
            o.observed_at,
            o.observed_at
        FROM supplier_product_observations o
        WHERE NOT EXISTS (
            SELECT 1
            FROM supplier_products sp
            WHERE sp.tenant_id = o.tenant_id
              AND sp.import_id = o.import_id
              AND sp.source_row_number = o.source_row_number
        );
        """
    )
    op.drop_table("supplier_product_observations")
    op.create_unique_constraint(
        "uq_supplier_products_import_row",
        "supplier_products",
        ["tenant_id", "import_id", "source_row_number"],
    )
    op.drop_constraint("fk_supplier_products_tenant_catalog_source", "supplier_products", type_="foreignkey")
    op.drop_constraint("uq_supplier_products_tenant_id_source", "supplier_products", type_="unique")
    op.drop_constraint("uq_supplier_products_tenant_id", "supplier_products", type_="unique")
    op.drop_constraint("ck_supplier_products_lifecycle_status", "supplier_products", type_="check")
    op.drop_column("supplier_products", "lifecycle_status")
    op.drop_column("supplier_products", "normalized_supplier_sku")
    op.drop_column("supplier_products", "catalog_source_id")
    op.drop_constraint("fk_catalog_imports_tenant_catalog_source", "catalog_imports", type_="foreignkey")
    op.drop_constraint("uq_catalog_imports_tenant_source_sha256", "catalog_imports", type_="unique")
    op.create_unique_constraint("uq_catalog_imports_tenant_sha256", "catalog_imports", ["tenant_id", "sha256"])
    op.drop_index("ix_catalog_sources_tenant_active", table_name="catalog_sources")
    op.drop_table("catalog_sources")
