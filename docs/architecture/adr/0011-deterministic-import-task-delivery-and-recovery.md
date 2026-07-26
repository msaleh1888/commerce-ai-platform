# ADR 0011: Deterministic Import Task Delivery and Recovery

## Status

Accepted for M3.

## Context

ADR 0004 requires at-least-once, idempotent Celery processing and ADR 0010 makes
PostgreSQL the authority for import dispatch. They do not define a canonical
route, a durable retry owner for pending outbox records, or how an abandoned
`processing` claim is recovered. Implicit Celery defaults can route a task to a
queue no worker consumes, and a process interruption can otherwise strand an
import indefinitely.

## Decision

The catalog-import route is the immutable tuple:

- task name: `commerce_ai_worker.process_import`;
- queue: `commerce_ai`; and
- routing key: `commerce_ai`.

The API publisher, scheduler, worker configuration, and tests import this route
from one framework-neutral contract owned by `commerce_ai_api.core.task_routing`.
The producer always supplies the queue and routing key explicitly. An outbox is
`dispatched` only after the broker accepts that canonical publish; this does not
mean the worker received, started, or completed the task.

A periodic Celery maintenance task invokes one system application use case that
claims a bounded, ordered batch of due outbox records across tenants. This is a
narrow operational authority, not a browser or tenant-administrator capability.
Each record stores attempt count, last safe error code, next-attempt time, and
a dispatch-attempt lease. A dispatcher atomically claims a pending record before
publishing. Only the matching claim may mark it dispatched or return it to
pending. An expired claim is recoverable, so publication remains at-least-once
without concurrent live dispatchers publishing the same record.

`ProcessImport` uses a durable claim with attempt count, lease expiry, stable
operation ID, and a generated processing-attempt fence. Product writes and
terminal transitions require the active fence, so a stale worker rolls back
instead of mutating a newer attempt. An active lease rejects concurrent effective
work. An expired processing lease is requeued through a new durable outbox
operation; bounded repeated abandonment reaches an audited terminal failure.
Import tasks use late acknowledgement and reject-on-worker-loss. Classified
permanent whole-import failures transition to `failed`; classified transient
failures use bounded task retry plus durable expiry recovery.

## Consequences

- Broker routing is testable without relying on Celery defaults.
- Broker recovery eventually revisits pending durable dispatch intent.
- Duplicate publication and delivery remain expected and harmless.
- Customer-initiated replay and general recovery history remain M3-03 scope.
- Redis and Celery result metadata never become workflow authority.

## Security and Tenant Impact

Task payloads contain only tenant ID, import ID, operation ID, and correlation
ID. Processing reloads and mutates records through tenant-scoped repositories.
The scheduler may discover due records globally only through its dedicated
system use case; each claimed record retains tenant scope and produces no
cross-tenant response.

## Migration Path

1. Add the canonical route contract and producer/worker assertions.
2. Persist dispatch attempt/backoff and processing lease metadata.
3. Add the bounded maintenance use case and periodic task adapter.
4. Classify processing failures and configure worker-loss redelivery.
5. Prove duplicate, stale-lease, broker-outage, and tenant-isolation behavior.

## Verification

- A published process task names the canonical queue and routing key.
- A broker failure stays pending and becomes due according to durable backoff.
- Two dispatchers create one live dispatch claim; duplicate delivery creates one
  effective product result.
- An active lease is not stolen; an expired lease is reclaimed.
- A permanent whole-import failure reaches one audited `failed` state.
- No route or task accesses outbox persistence directly.
