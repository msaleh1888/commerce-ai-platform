---
name: commerce-async-runtime-quality
description: Enforce deterministic runtime and customer-flow proof for every asynchronous workflow in the commerce AI platform. Use for task publishing, outbox dispatch, broker routing, workers, retries, scheduled work, and UI-visible background processing.
---

# Commerce Async Runtime Quality

Use this skill with the engineering-discipline, architecture, TDD, frontend-quality, and product-UX skills whenever work crosses a runtime boundary: API, durable outbox, broker, worker, scheduler, database, or customer-visible asynchronous state.

## Mandatory Two-Step Approval

An instruction to implement, fix, or change an asynchronous workflow authorizes **analysis only** first. Do not edit production code, tests, infrastructure configuration, or fixtures in that first response.

The analysis-only response MUST state:

```text
Customer workflow
- Starting screen:
- Customer action:
- Queued, processing, completed, partial, and failed UI states:
- Visible terminal success:
- Visible terminal failure:

Durable workflow
- API or initiating use case:
- PostgreSQL state transition and audit event:
- Durable outbox record:
- Task name:
- Canonical queue-routing source:
- Explicit producer route:
- Worker subscription:
- Worker use case:
- Tenant, operation, and correlation identifiers:
- Idempotency and retry behavior:
- Terminal cleanup:

Runtime proof plan
- Producer proof:
- Broker proof:
- Worker proof:
- PostgreSQL and audit proof:
- Connection-health proof:
- Customer UI proof:
```

Stop after the analysis-only response. Production edits require a later explicit user approval.

## Runtime Integrity Rules

- Every task MUST have one canonical task name and one canonical queue route from an approved shared configuration source.
- Producers MUST route explicitly to the canonical queue. Implicit Celery default-queue routing is prohibited.
- Workers MUST subscribe through the same canonical queue-routing source. Copied queue strings and independently configured defaults are prohibited.
- If no approved shared routing source exists, stop with `Decision needed before implementation`.
- Routes create durable state and invoke use cases only. They do not publish directly to the broker.
- The state transition, required audit event, and transactional outbox record commit together before dispatch.
- Dispatchers publish only durable identifiers, tenant context, operation ID, and correlation ID from the outbox record.
- Tasks deserialize that stable payload, resolve one use case through the worker composition root, and do not access repositories or ORM models directly.
- Duplicate delivery, retry, and repeated dispatch MUST produce no duplicate effective work.
- Every terminal outcome MUST be durable, audited where applicable, and available to the customer-facing workflow.
- Database sessions, broker connections, timers, retries, and subscriptions MUST have explicit lifecycle ownership and cleanup. Resource exhaustion is a completion blocker.

## Required Feature Proofs

Before implementation, define observable proofs for the applicable behaviors. These are required async-feature proofs, not bug-specific regression tests.

- The publisher uses the canonical task name and explicit canonical queue route.
- The worker consumes that canonical route.
- A publish failure leaves the outbox pending for recovery.
- A duplicate delivery returns the durable effective outcome without duplicate work.
- Invalid task identifiers, tenant context, operation ID, or correlation ID fail safely.
- Failure reaches the documented durable state and audit outcome.
- A terminal state stops polling, retries, timers, subscriptions, and repeat dispatch.
- Customer-visible status reflects durable server state, not browser inference.

## Required Runtime Evidence

Before completion, run the actual local runtime topology. Unit tests, mocks, direct task calls, API-only checks, CLI-only checks, and fixture inspection are insufficient.

The completion evidence MUST show:

1. Producer task name and explicit target queue.
2. Worker subscription to that exact queue.
3. Broker state with no task stranded in an unintended queue.
4. Worker logs receiving and executing the expected task identifiers.
5. PostgreSQL state transition and audit outcome.
6. Healthy database connection lifecycle with no exhaustion or leaked-client condition.
7. A customer UI flow reaches the terminal result through the browser.
8. For visible polling, the UI preserves prior successful content during at least two refresh cycles.

Operational evidence and customer evidence are separate gates. Broker and worker inspection prove runtime delivery; the browser proves the customer workflow.

## Stop Conditions

Do not implement or complete the workflow when any of these is true:

- Producer route and worker subscription are not proven identical.
- A queue name comes from an implicit default, copied literal, or independent configuration.
- A task is stranded in an unintended queue.
- Worker receipt and execution are not observed in the actual runtime.
- The customer UI cannot reach the durable terminal state.
- Connection exhaustion, leaked clients, unbounded retry, duplicate effective work, or stranded outbox state is observed.
- The proposed solution is a workaround instead of a durable configuration, lifecycle, or state correction.

## Completion Gate

Do not declare asynchronous work complete unless the report contains:

```text
Canonical task and queue route:
Producer evidence:
Worker evidence:
Broker evidence:
PostgreSQL and audit evidence:
Connection-health evidence:
Customer UI path:
Observed transient states:
Observed terminal state:
Polling observation, when applicable:
Missing prerequisite, unresolved defect, or Decision needed before implementation:
```
