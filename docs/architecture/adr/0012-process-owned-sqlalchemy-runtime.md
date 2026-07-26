# ADR 0012: Process-Owned SQLAlchemy Runtime

## Status

Accepted for M3.

## Context

Creating an SQLAlchemy engine for every API request, readiness probe, or worker
task creates a new connection pool whose connections outlive the unit of work.
Polling can therefore exhaust PostgreSQL even though individual sessions close.
API and Celery worker processes also have different fork and shutdown lifecycles.

## Decision

Each operating-system process owns one lazy SQLAlchemy engine and session
factory for a database URL. API request dependencies and readiness checks borrow
sessions/connections from that process runtime. The API disposes its runtime at
application shutdown.

Celery worker children create their runtime after fork and dispose it when that
child exits. A parent-created pool is never shared across worker children. Tests
may inject an explicit engine or session factory and must dispose what they own.

Runtime configuration sets an attributable `application_name`, bounded
`pool_size`, bounded `max_overflow`, `pool_timeout`, and `pool_pre_ping`. The
deployment connection budget is calculated from API processes, worker child
processes, and operational jobs before increasing concurrency.

Worker concurrency is explicit configuration, never Celery's host-derived
default. The local Compose topology uses two worker children with one database
connection each and an API maximum of ten connections, leaving defined
operational headroom below PostgreSQL's configured capacity.

Application use cases continue to own transaction scope. This decision changes
resource ownership, not repository or unit-of-work boundaries.

Each API and worker composition root loads the shared ORM model registry before
opening sessions so SQLAlchemy can resolve modular-monolith foreign-key targets.
The registry defines no workflow and grants no cross-domain repository access.

## Consequences

- Closing a request or task session returns its connection to a bounded reusable
  process pool.
- Readiness no longer allocates an untracked engine.
- Reload, shutdown, and worker-child exit explicitly release pools.
- Test overrides remain deterministic and cannot silently target developer data.

## Security and Tenant Impact

Connection reuse does not reuse sessions or tenant context. Every request/task
creates a fresh session and all protected repository calls still require tenant
scope. Database URLs and credentials remain process configuration.

## Verification

- Repeated successful and failing requests stay within the configured budget.
- Cancelled requests close sessions.
- API shutdown and Celery child shutdown dispose their engines.
- Readiness uses the existing runtime.
- Tests prove process/fork ownership without connecting to a developer database.
