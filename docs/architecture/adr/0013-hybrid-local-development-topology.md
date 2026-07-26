# ADR 0013: Hybrid Local Development Topology

## Status

Accepted for M3.

## Context

The final architecture requires Compose deployment parity, while local feature
development needs debugger-owned API, web, and worker processes. Requiring each
developer to start every process manually invites configuration and queue drift.

## Decision

Local development uses Docker Compose for PostgreSQL, Redis, Qdrant, MinIO, and
MinIO provisioning. VS Code owns migrations/seed setup plus the API, web, Celery
worker, and Celery scheduler through one compound launch action and shared local
environment contract.

The full `docker-compose.yml` remains the deployment-parity and CI topology. The
infrastructure-only local Compose file must not redefine application behavior;
queue names, database settings, storage settings, and origins remain consistent
with the full topology.

## Consequences

- A developer starts the complete local stack through one VS Code action.
- Application processes are debuggable and do not occupy Docker Desktop locally.
- CI and deployment continue to validate the full container topology.
- Setup tasks are idempotent and readiness-gated.

## Security and Tenant Impact

Only deterministic demo users are seeded locally. Shared secrets remain local
environment values and are not exposed to the browser. Local topology does not
weaken authentication, authorization, or tenant filtering.

## Verification

- Static tests validate Compose services and VS Code compound/task contracts.
- One clean local launch makes API, web, worker, scheduler, and infrastructure
  ready without a manual command sequence.
- Full Compose configuration and browser E2E remain green.
