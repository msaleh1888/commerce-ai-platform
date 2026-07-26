# M3-01 Async Import Runtime Correction Plan

## Status

Implemented and verified on 2026-07-23 after the decisions in **Approval Gates** were accepted.

This plan corrects defects found while manually validating M3-01. It does not silently redefine the M3 roadmap. Mixed-validity row outcomes remain M3-02. Duplicate-upload UX and general customer-initiated replay remain M3-03. Reliability behavior that is necessary to prevent ordinary valid imports from becoming permanently stranded is called out separately for an explicit scope decision.

## Governing Documents

- `docs/architecture/architecture-governance.md`
- `docs/architecture/final-target-architecture.md`
- `docs/architecture/canonical-backend-architecture.md`
- `docs/architecture/canonical-frontend-architecture.md`
- `docs/architecture/catalog-ingestion-contract.md`
- `docs/architecture/implementation-guide.md`
- ADR 0003: shared-schema multi-tenancy
- ADR 0004: Celery with idempotent processing
- ADR 0008: application-managed authentication and active tenant
- ADR 0009: S3-compatible immutable import artifacts
- ADR 0010: durable import dispatch outbox
- `docs/planning/m3-catalog-import-implementation-plan.md`

## Objective

Make the M3-01 valid import workflow deterministic and supportable across the real browser, API, PostgreSQL, MinIO, Redis, and Celery worker topology.

The completed workflow must:

1. Have a real customer sign-in entry point.
2. Publish the import task to one explicit canonical queue consumed by the worker.
3. Keep database connections within a defined process budget during polling and task execution.
4. Preserve import details during background refresh instead of blanking the screen.
5. Reach a durable, audited terminal state for success and applicable whole-import failure.
6. Prevent test suites from sending tasks to a developer's live broker or depending on local service availability.
7. Prove runtime delivery and customer behavior separately.

## Evidence Collected

### Observed facts

- `CeleryImportTaskPublisher` calls `send_task` without `queue` or `routing_key`, so Celery routes to its implicit `celery` queue.
- The worker subscribes only to `commerce_ai`.
- Live Redis contained one `commerce_ai_worker.process_import` message in `celery` and zero messages in `commerce_ai`. The message routing key was `celery`.
- The message origin was API process `21656`.
- The same API process owned exactly 100 established PostgreSQL TCP connections.
- PostgreSQL showed 100 idle client backends from the host and rejected new connections with `FATAL: sorry, too many clients already`.
- API request wiring creates a new SQLAlchemy engine and pool for every request. Worker wiring creates a new engine and pool for every task. Closed sessions return connections to those abandoned pools; the engines are not process-owned or explicitly disposed.
- Import polling runs every 1.5 seconds. Every poll replaces `ready` detail with a blocking `loading` state, causing the two detail panels to disappear and reappear.
- `ProcessImport` commits `queued -> processing` before artifact reading and parsing. An exception afterward has no transition to `failed`, and a redelivery cannot reclaim `processing`.
- `mark_failed` only accepts `created`, although whole-import failures can occur after `queued` or `processing`.
- The browser has no `/sign-in` route. An unauthenticated customer sees an instruction to sign in through the API.
- API and worker integration tests build the production Celery publisher. Their behavior changes depending on whether a developer's Redis is running, and they can place real messages in the local broker.
- The SQLite test composition root selects one process-global in-memory artifact store by inspecting the database dialect, allowing state to leak between tests and bypassing the production storage wiring explicitly.
- Playwright screenshot tests rely on the development-only demo fallback when the API is unreachable. They are not a real authenticated import workflow and behave differently if a local API happens to be running.
- Authentication and imports use two different public API environment variable names.
- Import detail returns every product and every raw-source object without pagination, up to the accepted 50,000-row limit.
- Import child tables use separate tenant and import foreign keys, or no import foreign key for supplier products. PostgreSQL therefore does not enforce that a child row's `tenant_id` matches the referenced import's tenant.

### Demonstrated root causes

1. **Queued forever:** producer and worker use different queue routes.
2. **Database exhaustion:** each API request creates a new engine/pool; polling rapidly leaves idle connections in many abandoned pools.
3. **Visible flicker:** polling overwrites usable `ready` content with blocking `loading` before every request.
4. **Processing forever after an exception:** the processing claim is durable, but failure/retry transitions after that claim are absent.
5. **Untrustworthy tests:** test composition reaches real infrastructure through production wiring and implicit development fallbacks.
6. **No customer E2E:** the API supports login, but the web application has no sign-in route or sign-out workflow.

### Unknowns that must remain explicit

- The current outbox row could not be queried because PostgreSQL had no available connection. Code behavior strongly indicates it was marked `dispatched`, but this was not observed directly.
- No evidence shows that the wrong-route build was deployed to a shared environment. The known affected message is local and from an unmerged branch.
- Production database `max_connections`, API process count, worker process count, and deployment pooler strategy are not yet selected. This plan defines a formula and local defaults, not invented production values.
- Existing ADRs do not name the owner of the canonical task-name/queue-route contract or the system authority that scans pending outbox records across tenants.

## Approval Gates

### Gate A - Canonical asynchronous routing

`Decision needed before implementation`

Approve an ADR defining:

- `commerce_ai_api.core.task_routing` as the shared runtime owner of immutable task name and queue route descriptors;
- one `PROCESS_IMPORT_ROUTE` containing the existing task name and the canonical `commerce_ai` queue;
- explicit producer `queue` and `routing_key` arguments;
- worker registration and subscription derived from the same descriptor;
- prohibition of environment-specific queue-name overrides that can diverge between producer and consumer;
- the meaning of `dispatched` as "broker accepted publication on the canonical route" only;
- Celery acknowledgement, retry, and worker-loss behavior for this task.

The task payload remains an application DTO owned by `catalog_ingestion`; the shared runtime descriptor must not contain business data or import application logic.

### Gate B - Durable pending-outbox retry authority

`Decision needed before implementation`

ADR 0010 permits a retryable worker or management entry point but does not define how it discovers work across tenants. Choose and authorize one operational pattern.

Recommended decision:

- a dedicated scheduler publishes a canonical `dispatch_pending_imports` maintenance task;
- a narrowly authorized system use case claims a bounded batch of pending or expired-dispatch-lease records;
- every claimed record retains its tenant ID, and the dispatcher reloads the import using that tenant before publication;
- browser actors cannot invoke global dispatch;
- publish attempts, safe error classification, retry time, and dispatch outcome are durable;
- broker publication remains outside a database transaction;
- concurrent dispatchers may produce duplicate delivery but never duplicate effective work.

This is a controlled operational capability, not a global customer data capability. Its authorization and audit semantics require an ADR.

### Gate C - Worker interruption recovery scope

`Decision needed before implementation`

The original M3-01 request deferred general transient recovery to M3-03, but the current async completion policy prohibits a task that can remain permanently `processing` after worker loss.

Recommended decision: move only the minimum durable processing lease and stale-claim recovery into this correction plan. Keep duplicate-upload presentation, manual replay, row checkpoints, and recovery history UX in M3-03.

### Gate D - Local development topology

`Decision needed before implementation`

The Final Target Architecture currently says Compose is the required local topology. The desired developer workflow runs PostgreSQL, Redis, Qdrant, and MinIO in Compose while VS Code owns API, web, worker, and scheduler processes.

Approve this hybrid topology as the standard interactive development profile while retaining full Compose as the CI, deployment-parity, and release-validation topology. One VS Code compound must start all local application processes; developers must not run each process manually.

### Gate E - Catalog-to-ingestion relational integrity

`Decision needed before implementation`

`supplier_products` is owned by `catalog`, while the referenced import is owned by `catalog_ingestion`. Adding a composite database foreign key would strengthen tenant integrity but would also create an explicit cross-domain schema dependency.

Recommended decision: approve `(tenant_id, import_id)` as a narrow public relational key exposed by `catalog_ingestion` for immutable product provenance. The catalog domain may reference that key in its migration but may not import ingestion ORM models or repositories. If this is rejected, the ADR must select another PostgreSQL-enforced provenance contract; application-only validation is insufficient for the platform's source-of-truth and tenant-isolation requirements.

## Scope Boundaries

### In scope

- Canonical task route and explicit producer/consumer configuration.
- Process-owned database engines and session factories with bounded pools and shutdown disposal.
- Isolated tests that never contact undeclared live services.
- Outbox dispatch semantics, bounded retry ownership, and safe operational visibility if Gate B is approved.
- Whole-import terminal failure and minimum interrupted-processing recovery if Gate C is approved.
- Stable polling, stale-response prevention, capability-aware upload controls, typed errors, and terminal cleanup.
- A separate M2 prerequisite slice for sign-in/sign-out UI.
- Real full-stack browser validation and operational runtime evidence.
- Composite tenant/import integrity constraints needed to enforce existing tenant rules.

### Out of scope

- M3-02 mixed-validity row conservation, row-level reason codes, and `partial` behavior.
- Customer-triggered replay and duplicate-upload UX beyond the minimum Gate C recovery decision.
- Retrieval, indexing, matching, review, and approval changes.
- A new broker or workflow engine.
- Production pool sizes without production deployment facts.
- Repair code for the one known local wrong-queue message.
- Unbounded import-history or administrative operations UI.

## Customer Workflow

- **Starting screen:** `/sign-in`, followed by `/imports` after successful authentication.
- **Customer action:** sign in as the seeded Northstar Catalog Manager, choose a valid CSV or JSON file, and select Upload once.
- **Upload pending:** existing detail remains visible when present; file control and Upload are disabled; a clear inline progress status is non-blocking.
- **Queued:** the accepted upload is visible immediately from the server-confirmed `202` response. The page distinguishes waiting for broker dispatch from waiting for worker claim without exposing Redis internals.
- **Processing:** the same detail panels remain mounted; status and audit history update in place.
- **Completed:** polling stops; normalized products, raw source, provenance, counts, and audit history remain visible and reloadable through URL selection.
- **Failed:** polling stops; a safe whole-import failure message and audit event are visible. Raw provider exceptions and credentials are never shown.
- **Partial:** reserved for M3-02 and not produced by this plan.
- **Permission denied:** a user with read but not create permission can inspect imports but does not receive an active upload control. FastAPI still enforces authorization.
- **Refresh failure with detail:** detail remains visible, a non-blocking error appears, and Retry is available.
- **Initial detail failure:** a blocking error is shown because no usable detail exists; Retry is available.
- **Visible terminal success:** `completed`, accurate counts, products, provenance, and lifecycle audit events.
- **Visible terminal failure:** `failed`, safe reason category, zero false success claims, and lifecycle audit evidence.

### Customer-only acceptance path

1. Open the web application.
2. Sign in through the web form.
3. Navigate to Imports.
4. Upload the checked-in valid fixture through the file picker.
5. Observe queued and processing information without panel disappearance.
6. Observe completed and inspect the expected product, raw source, provenance, counts, and audit timeline.
7. Reload the selected import URL and see the same server-confirmed terminal result.
8. Upload the checked-in whole-import failure fixture and observe a durable failed result.

API calls, DevTools login, CLI requests, database edits, and direct task invocation are operational diagnostics only and must not be reported as customer validation.

## Durable Workflow

- **Initiating use case:** authenticated `POST /imports` invokes `CreateImport`.
- **First transaction:** create or load the tenant-scoped reservation.
- **Storage boundary:** conditionally store immutable bytes through the ADR 0009 adapter outside a database transaction.
- **Second transaction:** record artifact metadata, queued transition, lifecycle audit, and one pending outbox record atomically.
- **Outbox dispatch:** publish the durable identifiers through the canonical explicit route; mark dispatched only after broker acceptance.
- **Task name:** existing `commerce_ai_worker.process_import`, unless Gate A ADR deliberately versions it.
- **Queue:** canonical `commerce_ai`, owned by the approved shared route descriptor.
- **Worker task:** validate a typed payload, establish correlation context, classify retryable versus permanent errors, and call one `ProcessImport` use case.
- **Identifiers:** import ID, tenant ID, operation ID, correlation ID, and broker delivery ID for telemetry only. Broker IDs are never business authority.
- **Processing claim:** atomic tenant/operation-aware claim with an approved lease if Gate C is accepted.
- **Product transaction:** valid M3-01 rows and completion transition commit atomically, so a failed transaction creates no partial effective product set.
- **Terminal success:** `processing -> completed` and one completion audit event.
- **Terminal failure:** an applicable named transition to `failed` and one safe failure audit event.
- **Idempotency:** duplicate dispatch or task delivery returns the durable outcome and creates no duplicate products or lifecycle events.
- **Terminal cleanup:** no pending frontend timers; no active processing lease; no repeated dispatch; sessions returned to the process-owned pool.

## Database Connection Budget

### Ownership

- One SQLAlchemy engine and session factory per API operating-system process.
- One SQLAlchemy engine and session factory per Celery worker child process, created after fork or lazily inside that process.
- One session per request or task, always closed by a context manager.
- Explicit engine disposal on API lifespan shutdown and Celery child shutdown.
- Readiness uses the process-owned engine instead of constructing a new pool per probe.
- Migrations and one-shot scripts own and dispose their separate engine explicitly.

### Budget formula

For each deployment:

```text
api_processes * (api_pool_size + api_max_overflow)
+ worker_children * (worker_pool_size + worker_max_overflow)
+ scheduler_and_migration_allowance
+ operator_and_monitoring_allowance
<= 80% of PostgreSQL max_connections
```

Recommended local starting budget after measurement:

- PostgreSQL `max_connections`: observed default 100.
- API: one process, pool size 5, max overflow 0.
- Worker: explicit local concurrency, one connection per executing child, no idle pool larger than one per child.
- Scheduler/migrations/operator reserve: at least 15 connections.
- Required steady-state proof: 200 detail requests and multiple worker tasks do not cause monotonically increasing connection count.

Pool size is configuration; queue names are protocol contracts and are not environment overrides.

## Frontend State Contract

Use a feature-owned hook/reducer. Do not let component markup become the workflow state machine.

```text
ImportWorkspaceState
  permission:
    readAllowed: boolean
    createAllowed: boolean
  selection:
    empty
    accepted(importId, filename, status=queued)
    initial_loading(importId)
    ready(importId, detail, refresh)
    blocking_error(importId, typedError)
  upload:
    idle
    submitting(filename)
    failed(filename, typedError)

refresh when selection is ready:
  idle
  refreshing
  failed(typedError)
```

Required transitions:

| From | Event | To | Content behavior |
| --- | --- | --- | --- |
| empty | upload submitted | empty + submitting | Keep page structure; disable duplicate submit. |
| any usable selection | upload submitted | same selection + submitting | Preserve selected detail. |
| submitting | server accepts | accepted with server-confirmed queued summary | Select new import, show queued immediately, and begin the first detail load. |
| accepted | first detail succeeds | ready + idle | Replace the summary with durable detail without blanking the workspace. |
| accepted | first detail fails | blocking error | Preserve import identity and offer Retry. |
| submitting | upload fails | previous selection + upload failed | Preserve previous detail and allow retry. |
| initial loading | load succeeds | ready + idle | Render durable detail. |
| initial loading | load fails | blocking error | Show Retry because no detail exists. |
| ready + idle | timer/manual refresh | ready + refreshing | Preserve all detail and controls. |
| ready + refreshing | refresh succeeds non-terminal | ready + idle, schedule next timer | Update in place. |
| ready + refreshing | refresh succeeds terminal | ready + idle, no timer | Stop polling. |
| ready + refreshing | refresh fails | ready + failed | Preserve detail; stop automatic retry; show Retry. |
| any request | selection changes or unmounts | abort old request | Stale response cannot overwrite new selection. |

Additional rules:

- Use `setTimeout` after a completed request, never overlapping intervals.
- One request may be active per selected import.
- Manual refresh cancels a pending timer and cannot create duplicate requests.
- Polling stops for `completed`, `failed`, and later `partial`.
- URL state owns the selected import ID so reload and navigation preserve context.
- The API client accepts `AbortSignal` and returns typed status/code errors.
- Use one shared public API base URL setting for auth and imports.
- No implicit demo fallback on network failure. Demo behavior, if retained elsewhere, must require an explicit mode.

## Failure Classification

| Failure | Classification | Durable behavior | Retry behavior | Customer behavior |
| --- | --- | --- | --- | --- |
| Broker unavailable before acceptance | transient dispatch | Outbox remains pending with safe attempt metadata. | Scheduler retries with bounded backoff. | Queued, delivery retrying. |
| Crash after publish before marking dispatched | ambiguous/at-least-once | Outbox remains retryable. | May republish. | No duplicate effective work. |
| Wrong task identifiers or tenant mismatch | permanent/security | No data mutation; safe audit/telemetry. | No retry. | Generic failed/unavailable result where an owned import exists. |
| Database unavailable before claim | transient | Import remains queued. | Celery bounded retry. | Queued. |
| Database unavailable after claim | transient | Processing lease eventually expires. | Redelivery reclaims after lease. | Processing, then recovery or failed after policy limit. |
| MinIO timeout/5xx | transient provider | No false completion. | Bounded retry. | Processing/retrying without raw error. |
| Missing recorded artifact version | permanent integrity | Import fails safely and is audited. | No blind retry. | Failed with safe integrity reason. |
| Hash or size mismatch | permanent integrity/security | Import fails closed and is audited. | No retry. | Failed with safe integrity reason. |
| Parsing/mapping/decimal failure for whole import | permanent input for M3-01 | Product transaction rolls back; import fails. | No retry. | Failed. M3-02 later converts eligible row errors to partial. |
| Worker process loss | transient interruption | Lease prevents simultaneous reclaim and eventually expires. | Redelivery/reaper resumes once. | Processing remains visible; no duplicate products. |
| Detail poll network failure with cached detail | presentation transient | Server state unchanged. | Manual retry after non-blocking error. | Existing detail stays visible. |
| Browser navigates during request | cancellation | Server state unchanged. | No client retry for aborted request. | New screen is not overwritten. |
| Session expires while polling | authorization | API returns 401. | Stop polling. | Redirect to sign-in with return path. |
| Capability changes while open | authorization | API returns 403. | Stop protected action. | Permission state, no false success. |

## Data Integrity Corrections

The existing architecture already requires database-enforced tenant invariants. The implementation must add or verify:

- a unique parent key suitable for `(tenant_id, import_id)` references;
- same-domain composite foreign keys from artifact, audit, and outbox rows to the matching tenant/import pair;
- the Gate E approved PostgreSQL-enforced provenance relationship from supplier products to their matching tenant/import pair;
- a supplier-product foreign key to its owning import;
- check constraints for import and outbox status values;
- non-negative byte/count constraints;
- consistency between outbox status and `dispatched_at`;
- transition methods that compare the expected current status atomically;
- application DTOs/domain entities returned from repositories instead of ORM models;
- a domain-owned typed import status and transition contract;
- no direct session commit inside repositories.

These constraints enforce existing ADR 0003 and catalog-ingestion rules; they do not introduce a new storage authority.

## Test Isolation Contract

- Unit and API contract tests receive explicit fake publisher and fake storage dependencies.
- No test chooses fake infrastructure by inspecting whether SQLAlchemy happens to use SQLite.
- No test uses a process-global mutable fake shared across cases.
- Broker contract tests use a dedicated test Redis database/namespace started for that suite and purge only that namespace under test ownership.
- PostgreSQL integration tests use an isolated test database/schema and never the developer database.
- Test settings fail closed when a required declared service is absent; they never fall through to developer defaults.
- Direct `task.run()` tests prove task-to-use-case wiring only and are labeled accordingly; they do not count as broker or worker runtime proof.
- Playwright smoke tests use either an explicit deterministic demo mode or the real full-stack environment. Network failure must not activate demo mode.
- Full-stack E2E signs in through the UI and uploads checked-in fixtures through the file input.

## Ordered Vertical Slices

Implementation uses strict red-green-refactor. Do not batch these slices.

### A1 - Approve canonical runtime contracts

- **Owner and permitted files:** architecture owner; new ADR plus affected architecture/runtime documents only.
- **Approved seam:** architecture governance review.
- **Red proof:** document the currently unresolved route owner, dispatch authority, worker acknowledgement semantics, and hybrid local topology.
- **Minimal green:** accept Gates A-E or explicitly defer a gate and narrow completion claims accordingly.
- **Refactor boundary:** no production code.
- **Focused verification:** documentation links and `git diff --check`.
- **Completion condition:** no implementation item relies on an unnamed owner or implicit default.

### T1 - Tests cannot reach undeclared live infrastructure

- **Owner and permitted files:** import test harness, composition overrides, import-focused tests.
- **Approved seam:** `POST /imports` test application with explicit test dependencies.
- **Red test and command:** add a test that fails if route tests attempt a Redis or MinIO socket connection; run `python -m pytest tests/integration/api/test_import_routes.py -q`.
- **Minimal green:** inject isolated publisher/storage/use-case dependencies; remove dialect-selected and process-global fake behavior from test composition.
- **Refactor boundary:** production provider contracts remain unchanged.
- **Focused verification:** API and dispatch test suites pass with Redis stopped and leave existing Redis queue lengths unchanged.
- **Completion condition:** repeated test runs are deterministic and broker-clean.

### D1 - API requests reuse one process-owned database engine

- **Owner and permitted files:** `db/session.py`, API lifespan/composition, database settings, DB lifecycle tests.
- **Approved seam:** request-scoped session dependency and API lifespan.
- **Red test and command:** repeated session dependency resolution creates more than one engine; run `python -m pytest tests/unit/db/test_session_runtime.py -q`.
- **Minimal green:** lazily create one engine/session factory per API process, apply measured pool settings, and dispose it at shutdown.
- **Refactor boundary:** preserve unit-of-work transaction ownership.
- **Focused verification:** focused test, auth/import API suites, readiness suite.
- **Completion condition:** repeated requests reuse the engine and every session closes on success, expected error, and cancellation.

### D2 - Worker children own bounded database engines

- **Owner and permitted files:** worker composition root, DB runtime helpers, worker lifecycle tests.
- **Approved seam:** worker task session context.
- **Red test and command:** repeated task session creation in one process creates multiple engines; run `python -m pytest tests/unit/worker/test_database_runtime.py -q`.
- **Minimal green:** initialize lazily after process start/fork, reuse per child, dispose on child shutdown, and configure explicit worker concurrency.
- **Refactor boundary:** task continues to invoke one use case only.
- **Focused verification:** worker unit and integration suites.
- **Completion condition:** connection upper bound follows the approved budget formula.

### Q1 - Producer and worker share one explicit task route

- **Owner and permitted files:** approved shared route module, Celery publisher, worker app/task registration, settings, Compose/VS Code configuration, routing tests.
- **Approved seam:** publisher call and worker registered queue.
- **Red test and command:** assert exact task name, queue, and routing key at publication and exact worker subscription; run `python -m pytest tests/unit/catalog_ingestion/test_celery_task_publisher.py tests/unit/worker/test_celery_app.py -q`.
- **Minimal green:** use the approved route descriptor in both producer and consumer; remove independent queue defaults/overrides.
- **Refactor boundary:** no business workflow moves into Celery adapters.
- **Focused verification:** routing unit tests and architecture check.
- **Completion condition:** no import task can be published through an implicit Celery default.

### O1 - Dispatch outcome means broker acceptance on the canonical route

- **Owner and permitted files:** catalog-ingestion dispatcher use case, repository DTOs, persistence tests.
- **Approved seam:** `DispatchPendingImportOutbox.execute`.
- **Red test and command:** broker failure stays pending; accepted publish marks dispatched; run `python -m pytest tests/integration/worker/test_import_dispatch.py -q`.
- **Minimal green:** reload tenant-scoped durable import state before publish, persist safe attempt metadata, and mark dispatched only after canonical-route acceptance.
- **Refactor boundary:** Redis/Celery result metadata remains non-authoritative.
- **Focused verification:** dispatch and tenant-isolation suites.
- **Completion condition:** dispatched is never interpreted as received, started, or completed.

### O2 - Pending outbox records receive bounded deterministic retry

- **Owner and permitted files:** Gate B approved scheduler/task adapter, dispatcher use case/repository, migrations, worker/Compose/VS Code wiring, tests.
- **Approved seam:** scheduled maintenance task -> dispatch use case.
- **Red test and command:** a publish failure followed by broker recovery remains pending until the approved retry path runs, then dispatches once effectively; run `python -m pytest tests/integration/worker/test_import_dispatch.py -q -k retry`.
- **Minimal green:** bounded batch claim, safe backoff metadata, global operational authority approved by ADR, and canonical scheduler route.
- **Refactor boundary:** no browser endpoint for global dispatch.
- **Focused verification:** scheduler/task wiring, dispatch integration, concurrent dispatcher, and tenant-isolation tests.
- **Completion condition:** broker recovery cannot leave a valid pending import permanently stranded.

### S1 - Import transitions are typed and database-enforced

- **Owner and permitted files:** catalog-ingestion domain/application contracts, repository, models/migration, persistence tests.
- **Approved seam:** tenant-scoped repository transition contract.
- **Red test and command:** invalid transitions and cross-tenant child references are rejected; run `python -m pytest tests/integration/persistence/test_import_persistence.py -q` against the isolated PostgreSQL test service.
- **Minimal green:** typed statuses, compare-and-set transitions, same-domain composite foreign keys, Gate E approved catalog provenance integrity, checks, and DTO/entity returns instead of ORM leakage.
- **Refactor boundary:** do not add M3-02 row outcomes.
- **Focused verification:** persistence, architecture, tenant-isolation suites.
- **Completion condition:** invalid state and tenant combinations cannot be committed.

### S2 - Whole-import processing failure reaches one terminal audit outcome

- **Owner and permitted files:** `ProcessImport`, application errors, repository transitions, worker tests.
- **Approved seam:** `ProcessImport.execute(ProcessImportCommand)`.
- **Red test and command:** a permanent artifact-integrity or whole-import parsing error after claim leaves `processing`; run `python -m pytest tests/integration/worker/test_import_tasks.py -q -k failure`.
- **Minimal green:** roll back product writes, classify the safe failure, transition to `failed` in a new transaction, and append one idempotent failure audit event.
- **Refactor boundary:** mixed-row partial behavior remains M3-02.
- **Focused verification:** worker, product-count, audit-count, and invalid-payload tests.
- **Completion condition:** no classified permanent error leaves `processing` or partial products.

### S3 - Worker interruption can be reclaimed without concurrent effective work

- **Owner and permitted files:** Gate C approved processing lease fields/rules, task retry configuration, worker tests.
- **Approved seam:** duplicate/redelivered task -> processing claim.
- **Red test and command:** worker loss after claim leaves a non-reclaimable import; run `python -m pytest tests/integration/worker/test_import_tasks.py -q -k interruption`.
- **Minimal green:** late acknowledgement and worker-loss policy, durable lease/attempt metadata, stale-claim recovery, bounded retries, and atomic product completion.
- **Refactor boundary:** no customer replay button or general M3-03 recovery history UI.
- **Focused verification:** active duplicate, stale lease, crash/redelivery, retry exhaustion, product/audit exactly-once tests.
- **Completion condition:** an active attempt is not duplicated and an abandoned attempt is not permanent.

### F1 - Import API client returns validated data and typed errors

- **Owner and permitted files:** approved shared API client config/error shape and import API adapter/tests.
- **Approved seam:** import feature API functions.
- **Red test and command:** 401, 403, 404, 422, 5xx, invalid JSON shape, and abort are distinguishable; run `npm --prefix apps/web exec tsx --test src/features/imports/tests/import-api.test.ts`.
- **Minimal green:** one public API base URL, response validation, typed safe errors, and `AbortSignal` support.
- **Refactor boundary:** do not migrate unrelated features unless required by the approved shared API-client contract.
- **Focused verification:** import API adapter tests and typecheck.
- **Completion condition:** UI state decisions do not parse error strings or guess status.

### F2 - Import detail is bounded and reloadable

- **Owner and permitted files:** import query use case/repository, typed API schemas, route, import API adapter/view model/table controls, focused tests.
- **Approved seam:** tenant-scoped `GET /imports/{import_id}` detail and product-page contract.
- **Red test and command:** a valid 50,000-row import produces one unbounded response; Tenant B can probe pagination metadata for Tenant A; run `python -m pytest tests/integration/api/test_import_routes.py -q -k pagination` and `npm --prefix apps/web exec tsx --test src/features/imports/tests/import-api.test.ts`.
- **Minimal green:** add a bounded keyset-paginated product result with a documented maximum page size, stable source-row ordering, typed response schemas, and URL-owned page/cursor state. Keep import summary, counts, provenance metadata, and lifecycle audit authoritative and tenant-scoped.
- **Refactor boundary:** do not add M3-02 row-outcome pagination or an import-history list.
- **Focused verification:** API query, tenant-isolation, frontend adapter, navigation, and typecheck suites.
- **Completion condition:** response size is bounded independently of the accepted file row limit, and reload preserves selected import and product page.

### F3 - Polling preserves detail and stops deterministically

- **Owner and permitted files:** import feature hook/state/view model/component/tests.
- **Approved seam:** import feature interaction state and rendered behavior.
- **Red test and command:** two refresh cycles replace existing cards with loading; run `npm --prefix apps/web exec tsx --test src/features/imports/tests/import-workspace.test.tsx`.
- **Minimal green:** implement the approved state contract, non-overlapping timeout, refresh indicator, cached-detail error, retry, abort, and terminal cleanup.
- **Refactor boundary:** keep feature state in `features/imports`; shared UI remains presentational.
- **Focused verification:** behavior tests with fake timers plus typecheck.
- **Completion condition:** cards remain visible through at least two polls and no timer/request survives a terminal state or unmount.

### F4 - Upload, selection, and authorization cannot race

- **Owner and permitted files:** import feature hook/state/component/tests and import route URL composition.
- **Approved seam:** browser upload and selection behavior.
- **Red test and command:** old poll response overwrites a newly uploaded/selected import; viewer sees an actionable Upload button; run `npm --prefix apps/web exec tsx --test src/features/imports/tests/import-workspace.test.tsx`.
- **Minimal green:** request identity/abort, separate upload state, duplicate-submit prevention, create-capability presentation, and URL-owned selected import ID.
- **Refactor boundary:** no import-history feature.
- **Focused verification:** interaction tests, navigation test, typecheck.
- **Completion condition:** stale work cannot replace current content and read-only users cannot initiate an upload from the UI.

### A2 - Customer sign-in and sign-out entry exists (separate M2 prerequisite PR)

- **Owner and permitted files:** auth feature, `(public)` sign-in route, authenticated boundary, shell user action, auth tests.
- **Approved seam:** browser form -> existing FastAPI auth API.
- **Red test and command:** unauthenticated `/imports` has no customer action that can create a session; run `npm --prefix apps/web exec tsx --test src/features/auth/tests/sign-in.test.tsx`.
- **Minimal green:** accessible sign-in form, pending/invalid/network states, safe return path, authenticated redirect, and sign-out action.
- **Refactor boundary:** no signup, reset, invitation, SSO, or identity-provider change.
- **Focused verification:** auth feature tests, API auth suite, browser sign-in/sign-out flow, typecheck.
- **Completion condition:** customer validation requires no DevTools or API login.

### R1 - One VS Code compound starts the approved local topology

- **Owner and permitted files:** approved local Compose profile, `.vscode/tasks.json`, `.vscode/launch.json`, environment example, runtime documentation/tests.
- **Approved seam:** one VS Code compound action.
- **Red test and command:** current repository has no launch compound and queue/scheduler settings can diverge; run `python -m pytest tests/unit/infrastructure/test_local_dev_topology.py -q`.
- **Minimal green:** start infra, migrate/seed once, then API, web, worker, and approved scheduler with shared environment contracts and readiness dependencies.
- **Refactor boundary:** full Compose remains unchanged as deployment-parity topology except for canonical settings.
- **Focused verification:** Compose config, task/launch schema checks, local startup smoke.
- **Completion condition:** no manual sequence of application-process commands is required.

### E1 - Real runtime and customer acceptance proof

- **Owner and permitted files:** full-stack Playwright workflow, checked-in valid/failure fixtures, CI Compose job, evidence output.
- **Approved seam:** browser UI plus separate operational observations.
- **Red test and command:** current screenshot smoke cannot authenticate or complete an import; run `npm --prefix apps/web exec playwright test --config=playwright.full-stack.config.ts`.
- **Minimal green:** run full Compose, sign in through UI, upload through file input, preserve content through polling, and reach completed/failed terminal states.
- **Refactor boundary:** no mocked broker, direct task call, DevTools login, or artificial production delay.
- **Focused verification:** desktop `1440x1024`, mobile `390x844`, full Compose E2E, architecture check, build, and diff check.
- **Completion condition:** all evidence in **Runtime Proof Plan** is captured from one clean run.

## Delivery Sequence

```text
A1 architecture decisions
  |
  +--> A2 M2 sign-in prerequisite --------------------+
  |                                                    |
  +--> T1 isolated test boundaries                     |
          |                                            |
          +--> D1 API DB lifecycle --> D2 worker DB ---+
          |                                            |
          +--> Q1 canonical route --> O1 semantics ----+--> O2 durable retry
          |                                            |         |
          +--> S1 typed state/integrity --> S2 failure +--> S3 interruption recovery
          |                                                      |
          +--> F1 typed client --> F2 bounded detail ------------+
                                   |                              |
                                   +--> F3 stable polling --> F4 races
                                                                  |
R1 approved one-action local topology -----------------------------+
                                                                  |
                                                                  v
                                                          E1 full-stack proof
```

`A2` may be delivered as its own M2 completion PR. `E1` cannot pass before it merges. `O2` and `S3` require Gates B and C; if either gate is rejected, this plan must be revised and M3-01 cannot claim the corresponding recovery guarantee.

## Edge-Case Matrix

The implementation and tests must cover the applicable rows without pulling M3-02 behavior into this plan.

### Routing and dispatch

- Producer starts before worker.
- Worker starts before producer.
- Broker unavailable during immediate dispatch.
- Broker accepts then API crashes before outbox update.
- Two dispatchers publish the same record.
- Unknown task name or queue is rejected by tests/configuration.
- Legacy local `celery` message remains outside canonical consumption and is handled only by approved local cleanup.
- Pending batch is larger than one scheduler iteration.
- One failing record does not starve later records indefinitely.

### Worker and state

- Duplicate delivery before claim, during active processing, after completion, and after failure.
- Wrong tenant, import ID, operation ID, or correlation ID.
- Import deleted or missing before task execution.
- Artifact missing, inaccessible, wrong version, wrong size, or wrong hash.
- Database failure before claim, during product transaction, and during terminal transition.
- Worker graceful shutdown and abrupt loss.
- Retry limit exhausted.
- Completion transaction replay after ambiguous commit result.
- Zero-row valid-shape file behavior is explicitly decided and tested.
- JSON nested values, nulls, duplicate CSV headers, decimal edge values, and overlong currency are classified safely. Mixed-row outcomes remain M3-02.

### Database lifecycle

- Successful, 401, 403, 404, 422, and 500 requests release sessions.
- Cancelled browser request releases its session.
- Uvicorn reload disposes the old process engine.
- Celery child restart disposes its engine.
- Readiness probes do not create new pools.
- Test processes cannot connect to the developer database accidentally.
- Pool exhaustion produces a bounded safe failure, not an unbounded hang.

### Browser behavior

- First load, empty, upload pending, queued, processing, completed, failed, permission denied, blocking load failure, and non-blocking refresh failure.
- Two successful refresh cycles preserve detail.
- Manual refresh while a timer is pending.
- Upload while old detail is polling.
- Navigate away or select another import during a request.
- Session expires during upload or polling.
- Fast completion before the first detail poll.
- Long queued/processing duration without layout movement or request overlap.
- Reload, back/forward navigation, desktop, and mobile.
- Raw-source and long filename content wraps or scrolls without page overflow.
- Large product results use bounded pagination rather than an unbounded payload.

### Security and tenant isolation

- Acme cannot read, infer, dispatch, process, or list Northstar import data.
- Composite foreign keys reject cross-tenant child rows.
- Viewer can read only where allowed and cannot upload.
- Cookie/session failures do not activate demo data.
- API responses, task payloads, logs, audits, and UI omit credentials and raw provider exceptions.
- Object storage access always uses the recorded version and verifies hash/size.

## Legacy Local State

The known wrong-queue message and exhausted development database were produced by an unmerged local branch. Do not add production recovery behavior solely to preserve that disposable state.

Before the final clean runtime proof:

1. Identify whether any non-local environment ever ran the wrong publisher.
2. If the answer is no, request explicit approval to reset only the named local development project state or remove only the verified message/import records.
3. If the answer is yes, stop. Design a tenant-scoped, audited repair operation under M3-03 and approve it before touching shared data.
4. Never clear all Redis keys or database records without resolving exact ownership and receiving destructive-action approval.

## Runtime Proof Plan

- **Producer proof:** log/capture the process-import task name, operation/correlation identifiers, and explicit canonical queue without raw customer data.
- **Broker proof:** canonical queue receives the task; unintended `celery` queue receives none from the clean run; no task remains stranded after terminal completion.
- **Worker proof:** worker startup lists the canonical subscription; logs show receipt and execution of the same safe identifiers.
- **PostgreSQL proof:** import and audit show queued, processing, and completed or failed; outbox semantics match broker acceptance; product and audit counts are exactly once.
- **Connection-health proof:** attributed `application_name` counts remain within budget through repeated polling and multiple imports; no `too many clients` log entries occur.
- **Customer UI proof:** UI sign-in, file-picker upload, stable queued/processing refresh, terminal success, terminal failure, retry presentation, and reload all work without developer tools.
- **Responsive proof:** inspect desktop and mobile screenshots after real data renders for clipping, overlap, horizontal overflow, inaccessible actions, and unstable panel height.
- **Test-isolation proof:** before/after queue lengths and developer database connection counts do not change when isolated unit/API tests run.

## Required Verification

Run only after the corresponding slices exist:

```text
python tools/architecture/check_boundaries.py
python -m pytest tests/unit tests/integration
npm --prefix apps/web run test
npm --prefix apps/web run typecheck
npm --prefix apps/web run build
docker compose config --quiet
full Compose browser E2E
git diff --check
```

Focused red-green commands must be recorded slice by slice. A final green suite without the expected red evidence does not satisfy the repository TDD contract.

## Completion Report Template

```text
Affected domains:
Governing documents and ADRs:
Approved canonical task and queue route:
Producer evidence:
Worker evidence:
Broker evidence:
PostgreSQL and audit evidence:
Connection budget and observed counts:
Tenant and authorization evidence:
Idempotency and retry evidence:
Customer UI path:
Observed transient states:
Observed terminal success and failure:
Polling observation across two cycles:
Desktop and mobile observations:
Tests and architecture checks:
Missing prerequisite, unresolved defect, or Decision needed before implementation:
```

M3-01 must not be called customer-testable until the M2 sign-in prerequisite is merged, and it must not be called runtime-complete while a canonical-route task, database connection leak, stranded outbox, or non-reclaimable processing state remains.
