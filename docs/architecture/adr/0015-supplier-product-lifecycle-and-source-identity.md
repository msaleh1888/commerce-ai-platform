# ADR 0015: Supplier-Product Source Identity and Lifecycle

## Status

Accepted for M4.

## Context

M3 persists a supplier product for each `(tenant_id, import_id, source_row_number)`. That preserves import-row provenance, but it cannot represent one supplier product across successive imports. The current `source_id` is the fixed value `browser_upload`, so it does not identify the supplier catalog from which a product originated. A lifecycle-status filter would therefore label historical import rows rather than an auditable current supplier-product state.

The M4 roadmap requires lifecycle-status filtering. It also mentions canonical products, while the final architecture and ADR 0005 reserve risky catalog mutations for authorized approval execution. The platform needs a durable source identity, a stable supplier-product identity, lifecycle semantics, and a clear boundary before either capability is implemented.

## Options Considered

### Keep import-row identity as the supplier-product identity

Rejected. Repeated supplier uploads create distinct products, so no lifecycle state can transition across imports and customers see duplicates instead of a current supplier catalog.

### Identify a supplier product by tenant and supplier SKU only

Rejected. Supplier SKUs are only unique within a supplier catalog. This would allow two sources belonging to the same tenant to overwrite each other.

### Infer a source from filename, brand, or row values

Rejected. These values are mutable and untrusted, so inference would make identity non-deterministic and could silently combine unrelated catalogs.

### Create or link canonical products while processing imports

Rejected. This is a risky catalog mutation and violates ADR 0005. Ingestion may produce supplier-product evidence only.

### Use a tenant-owned catalog source and normalized supplier SKU

Accepted. A source selected by the catalog manager supplies the missing stable scope. Ingestion records immutable observations, while catalog maintains the current supplier-product projection and lifecycle state.

## Decision

### Catalog Sources

`catalog_ingestion` owns tenant-scoped catalog sources. A catalog source is a durable supplier-catalog identity with an immutable ID, a tenant-scoped normalized display-name key, a display name, creation metadata, and an active flag. Its relational public key is `(tenant_id, catalog_source_id)`.

The Imports UI MUST require the customer to select an active catalog source before upload. It MUST provide a customer-visible source-creation flow for a catalog manager when no appropriate source exists. Source creation is a named `catalog_ingestion` application use case; an import route MUST NOT create a source implicitly. A source may not be selected across tenant boundaries.

Existing M3 imports with `source_id = browser_upload` migrate to one legacy `browser_upload` source per tenant. That legacy source preserves historical provenance only. New imports MUST use a customer-selected source ID and MUST NOT infer a source from filename, supplier SKU, brand, category, or row data.

### Stable Supplier-Product Identity and Evidence

`catalog` owns the current supplier-product projection. Its stable business identity is:

```text
(tenant_id, catalog_source_id, normalized_supplier_sku)
```

The database enforces that identity with a unique constraint. Normalization is deterministic: trim outer whitespace, collapse internal whitespace, and apply Unicode case folding. A blank supplier SKU remains an invalid import row.

`catalog` also owns immutable supplier-product observations. Each accepted import row creates, or idempotently reuses, exactly one observation keyed by `(tenant_id, import_id, source_row_number)`. The observation references the stable supplier product and preserves the import ID, source row, raw input, normalized values, mapping version, and observed time. The current supplier-product projection is updated from that observation in the same application operation.

An import retry or duplicate task delivery MUST reuse the same observation and produce no duplicate effective product update, lifecycle transition, or audit event. Historical observations are never overwritten when a newer observation updates the current projection.

### Lifecycle State

Each current supplier product has exactly one lifecycle status:

| Status | Meaning |
| --- | --- |
| `active` | The latest accepted observation explicitly says the supplier offers the product. |
| `inactive` | The latest accepted observation explicitly says the supplier no longer offers the product. |
| `unknown` | The latest accepted observation has no availability assertion. |

M4 accepts an optional `availability_status` source header. Its values are case-insensitive after trim and whitespace normalization:

| Input | Effective status |
| --- | --- |
| `active` | `active` |
| `inactive` | `inactive` |
| header absent or blank | `unknown` |
| any other nonblank value | typed row failure `unsupported_availability_status` |

An accepted observation changes lifecycle status only through the `catalog_ingestion` processing use case invoking the public catalog upsert contract. No route, worker task, repository, search use case, or frontend code may write lifecycle state directly. Reprocessing an identical import is idempotent. A product absent from a later import retains its previous status; M4 has no approved full-snapshot absence semantics.

When the effective status changes, catalog emits one typed lifecycle-change event through the public `audit` contract. The audit event contains tenant ID, supplier-product ID, catalog-source ID, prior status, new status, import ID, source row, operation ID, and correlation ID. It contains no raw catalog row. No event is emitted when the effective status is unchanged.

### Browser and Search Semantics

Browser and lexical search default to `active` and `unknown` supplier products. `inactive` products are returned only when the customer explicitly includes `inactive` in a lifecycle-status filter. The status filter accepts one or more canonical values and executes in PostgreSQL before sorting, ranking, cursor creation, limit, and result return. A cursor binds the canonical status filter set; it cannot be reused with a changed status selection.

Status is current-state metadata, not a canonical-product claim, a matching signal, an approval decision, or a source-of-truth replacement for immutable observations.

### Canonical-Product Boundary

M4 MUST NOT create canonical products, update canonical products, create supplier-to-canonical links, or infer canonical links. Supplier-product source identity and lifecycle state are not approval execution.

Only the future M6 approval execution use case, subject to ADR 0005, may make a risky canonical catalog mutation. Any proposal to create or link canonical products earlier requires a new ADR that defines authorization, operation idempotency, audit, rollback, and customer review evidence.

## Consequences

- Catalog managers can distinguish a current supplier product from historical observations and can safely filter operational work by lifecycle status.
- Imports require an explicit source-selection interaction, and source management becomes a prerequisite customer capability for M4-04.
- The M3 import-row product schema is migrated into a stable current projection plus immutable observations. Existing evidence remains queryable.
- Current browser/detail/search contracts gain source and lifecycle metadata only through catalog and retrieval application DTOs. Routes and tasks retain their existing adapter-only role.
- Search and browser defaults intentionally hide inactive products but never destroy or mutate them.
- No Qdrant, LLM, matching, review, approval execution, or canonical mutation is introduced by this decision.

## Migration Path

1. Create tenant-scoped `catalog_sources` and backfill one legacy `browser_upload` source per tenant referenced by existing imports.
2. Add `catalog_source_id`, normalized supplier SKU, lifecycle status, and lifecycle observation metadata to the current supplier-product projection.
3. Create immutable supplier-product observations from every existing supplier-product/import-row record. Preserve raw values and provenance.
4. For duplicate legacy rows sharing the new stable identity, choose the row with greatest `updated_at`, then greatest immutable product ID, as the current projection. Preserve every other row as an observation. Assign `unknown` lifecycle status to all migrated products because M3 data has no availability assertion.
5. Add composite tenant/source and stable-identity foreign keys and unique constraints only after the backfill is valid. Remove the obsolete import-row-only supplier-product uniqueness only after observation integrity replaces it.
6. Version the intake mapper as `m4_supplier_v1`, requiring a source ID outside the file and accepting optional `availability_status`. Existing M3 imports keep their recorded `m3_supplier_v1` mapping version.
7. Deploy source selection/creation, lifecycle display/filtering, and the updated import path together. A failed migration must roll back schema additions without deleting existing import evidence. The production migration plan must be rehearsed against a copy of representative data.

Migrations do not emit customer audit events for legacy backfill. The migration itself is recorded through deployment and migration evidence; domain audit begins for new effective lifecycle changes.

## Affected Domains and Boundaries

| Domain | Responsibility |
| --- | --- |
| `catalog_ingestion` | Source registry, selected source validation, import mapper, row validation, and invocation of catalog upsert contract. |
| `catalog` | Current supplier-product projection, immutable observations, stable identity, and lifecycle state. |
| `audit` | Append-only lifecycle-change event through its public application contract. |
| `retrieval` | Validates canonical status filters and binds them into lexical cursor/query behavior. |
| `web` | Source-selection/creation and read-only lifecycle filter presentation; no durable state authority. |
| `approval` | No M4 change. Retains exclusive authority for risky canonical mutation. |

Cross-domain collaboration uses public application DTOs/contracts and typed events only. No domain imports another domain's ORM models or repositories.

## Security, Tenant, and Privacy Impact

- Every source, current supplier product, observation, lifecycle transition, audit event, browser query, and retrieval query is scoped by tenant ID.
- Source IDs are opaque. A source belonging to another tenant is indistinguishable from an unknown source to an unauthorized caller.
- Source display names and safe lifecycle status may appear in the UI. Raw supplier rows remain evidence data and are exposed only through existing tenant-authorized detail contracts.
- A catalog-manager capability is required to create sources, upload to a source, and view lifecycle metadata. Authorization remains enforced by API dependencies and application use cases, not the browser.

## Verification and Required Document Changes

Before M4-04 merges:

1. Update `catalog-ingestion-contract.md`, catalog/retrieval public contracts, API schemas, and UI route contracts to reflect this ADR.
2. Add migration upgrade/downgrade tests for source backfill, observations, stable identity, uniqueness, and legacy data preservation.
3. Add unit and integration tests for source tenant isolation, source selection, normalized SKU identity, idempotent retry, unsupported availability row failure, unchanged-status no-op, changed-status audit, absence retention, default visibility, explicit inactive filtering, and cursor mismatch.
4. Run `python tools/architecture/check_boundaries.py` for every code change.
5. Prove the customer browser flow: sign in as a catalog manager, create or select a source, upload a CSV through the UI, see `active`/`unknown`/`inactive` results, filter Products and Search, inspect source evidence, and verify another tenant cannot access source, product, observation, or search evidence. Exercise the same flow at desktop and mobile widths.

## Reconsider When

- A source is explicitly configured as a complete snapshot feed and needs absence-driven deactivation semantics.
- Supplier SKU normalization requires source-specific rules.
- Canonical-product execution is ready for M6 approval, audit, rollback, and evaluation controls.
