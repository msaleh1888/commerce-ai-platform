# ADR 0014: Tenant-Composite Import Provenance Integrity

## Status

Accepted for M3.

## Context

Catalog-ingestion child records and catalog supplier products carry both
`tenant_id` and `import_id`. Independent foreign keys can each reference valid
rows while allowing a child's tenant to disagree with the referenced import's
tenant. The catalog domain needs provenance integrity without importing the
catalog-ingestion domain's ORM model or repository.

## Decision

`catalog_ingestion` exposes `(tenant_id, import_id)` as a public relational key
through a unique database constraint. Its artifact, row, audit, and outbox
records reference that composite key. Catalog supplier-product provenance also
references the same public composite key at the database boundary.

This foreign key is a relational integrity contract only. It does not permit
catalog code to import catalog-ingestion ORM models/repositories or mutate import
state. Cross-domain workflow collaboration still uses public application
contracts.

Import statuses use typed domain values, database check constraints, and atomic
compare-and-set repository transitions. Persistence adapters return domain or
application DTOs rather than ORM objects.

## Consequences

- PostgreSQL rejects cross-tenant import provenance even when both IDs exist.
- Status values and valid transitions have one domain-owned definition.
- Migration ordering must create the public composite key before child keys.
- Deleting imports remains restricted by provenance references.

## Security and Tenant Impact

The composite key makes tenant ownership an enforced part of every import
reference. Repository APIs remain tenant-scoped, and unauthorized callers cannot
infer whether another tenant's import exists.

## Verification

- Persistence tests reject every cross-tenant child/provenance combination.
- Invalid status values and invalid compare-and-set transitions fail.
- Architecture checks reject cross-domain ORM/repository imports.
- Tenant A and Tenant B API/task tests remain isolated.
