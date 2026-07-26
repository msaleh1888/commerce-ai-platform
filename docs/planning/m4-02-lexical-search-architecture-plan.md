# M4-02 Lexical Search Architecture and Detailed Implementation Plan

## Purpose

M4-02 delivers the first real catalog search workflow. An authorized tenant user
searches persisted supplier products through a deterministic PostgreSQL lexical
baseline and sees ranked results with field-level evidence. This is the baseline
for M5 dense and hybrid retrieval comparison.

M4-02 owns the retrieval domain and /search. It runs in parallel with M4-01:
M4-01 owns product browsing and details; M4-02 owns no product-browser route.
Both use the catalog public application read contract. Normal merge conflicts in
that contract or main router registration do not permit a contract change.

## Binding Architecture

| Concern | Decision |
| --- | --- |
| Product authority | catalog owns supplier-product records; PostgreSQL is authoritative. |
| Retrieval ownership | retrieval owns lexical query composition, configuration, result ranking, and evidence. |
| Cross-domain boundary | retrieval application imports catalog application contracts/DTOs only. It never imports catalog ORM models, repositories, migrations, or ingestion internals. |
| Physical query | The catalog public reader executes PostgreSQL full-text search from a plain-data specification and returns typed document matches, never ORM models. |
| Mode | lexical_postgres_fts_v1: PostgreSQL simple dictionary, weighted fields, plainto_tsquery, ts_rank_cd, deterministic product-ID tie-break. |
| Isolation | Tenant and every filter predicate execute in SQL before rank/result return. Python post-filtering is prohibited. |
| Scope | Supplier products only. No Qdrant, embeddings, dense/hybrid mode, LLM, task, outbox, audit write, or mutation. |
| Access | API requires catalog.product:read; active tenant is server-derived. |
| Evaluation | Results identify mode/configuration but make no quality-metric claim. Frozen-corpus lexical evaluation is separate evidence work. |

This follows final-target architecture, retrieval/indexing contract, canonical
backend/frontend architecture, and ADRs 0002, 0003, 0006, 0007, and 0008.
No ADR is required: retrieval depending on catalog public read contracts and
PostgreSQL lexical baseline are already approved decisions.

## Search Contract

### Indexed fields and ranking

| Weight | Fields |
| --- | --- |
| A | title, supplier SKU, GTIN, manufacturer part number |
| B | brand |
| C | category |

Use to_tsvector(simple, ...) and plainto_tsquery(simple, normalizedQuery).
The simple dictionary preserves product identifiers and avoids unsupported
language-stemming claims. User input is plain text, never PostgreSQL query
syntax. Score is ranking evidence, never confidence or a percentage.

GET /search/products requires catalog.product:read.

| Parameter | Rule |
| --- | --- |
| q | Required after trim; 1 through 200 Unicode code points. Whitespace only returns 422 invalid_search_query. |
| cursor | Optional opaque v1 cursor containing query hash, config ID, asOf, rank, and product ID. Query/config mismatch returns 422 invalid_search_cursor. |
| limit | Default 20, inclusive 1 through 50. |

First page captures UTC asOf. Every page filters updated_at <= asOf and keysets
by rank descending then product ID ascending. Cursor binds normalized query and
configuration. New or updated products appear on a new search, not within an
existing sequence.

M4-02 adds no metadata filters. Brand/category/price/status filters belong to a
separate M4 task. Supplier products currently have no lifecycle-status field, so
this task must not invent one.

Response contains query, mode lexical, configuration id/version, items,
nextCursor, and limit. Each item contains product ID, one-based position, title,
SKU, nullable brand/category, price/currency, score, matchedFields, import ID,
and source row. It contains no tenant ID, raw source, or unbounded payload.

## UX State Contract

The page is a focused workspace for Merchandisers and Catalog Managers:
one search input, explicit submit, Lexical baseline/configuration label, one
ranked table, and compact evidence below each result. No dashboard cards, fake
metrics, confidence badge, or canonical-product claim.

    idle (no query, no request)
    submit valid query -> initial_loading -> ready | zero_results | blocking_error | denied | unauthenticated
    ready + changed query -> searching (previous results remain) -> ready | refresh_failed
    ready + next page -> paging (previous results remain) -> ready | refresh_failed
    tenant change/capability loss -> clear old results -> idle or denied

The URL query/cursor changes only after successful results render. Result rows
show position, product, SKU, price, matched fields, and source import/row. A
zero-result state retains the submitted query. Test desktop 1440x1024 and mobile
390x844.

## Edge Cases

| Edge case | Required behavior |
| --- | --- |
| Punctuation/operators | plainto_tsquery treats them as plain input; no operator syntax runs. |
| Empty query | UI sends no request; direct API gets typed 422. |
| Invalid cursor | Typed 422; UI preserves last results and offers restart from first page. |
| Reused cursor | API rejects a cursor for another normalized query/configuration. |
| Equal rank | Product ID ascending tie-break is deterministic. |
| Tenant A matches only Tenant B | Zero results; no count, ID, or evidence leak. |
| Null optional fields | Contribute no token and do not break document creation. |
| Identifier-only query | SKU, GTIN, and MPN receive A weight. |
| Session/tenant changes | Abort and request-generation guard block stale rendering; old tenant data clears first. |
| Network failure after success | Existing results remain with non-blocking retry. |
| M5 mode request | Endpoint only supports lexical and cannot imply dense/hybrid availability. |

## Detailed Execution Tasks

### Task 1: Define Catalog Public Lexical-Document Contract

Behavior: retrieval receives typed searchable catalog documents without
depending on catalog persistence internals.

Files: catalog application contracts and DTOs; catalog contract tests.

Red:
1. Add a public-seam test proving search reader requires tenant ID.
2. Assert it returns typed document matches, not ORM models.
3. Run python -m pytest tests/unit/catalog -q and record missing contract failure.

Green:
1. Add plain-data LexicalDocumentQuery and LexicalDocumentMatchDTO.
2. Include tenant ID, normalized query, snapshot, keyset position, limit,
   display fields, rank input, and database-computed matched fields.
3. Add CatalogLexicalDocumentReader.search(...).

Refactor limit: no HTTP, SQLAlchemy, retrieval framework type, or raw source in
this catalog contract.

Done: retrieval can import catalog application types only.

### Task 2: Add PostgreSQL Full-Text Index Migration

Behavior: database supports tenant-scoped weighted lexical retrieval.

Files: one new Alembic migration and migration/persistence tests.

Red:
1. Add migration test asserting required GIN expression index exists.
2. Assert expression uses coalesce nullable fields and documented weights.
3. Run focused migration test; expected failure is missing index.

Green:
1. Create reversible GIN index for weighted supplier-product lexical expression.
2. Use simple dictionary, setweight, title/SKU/GTIN/MPN A, brand B, category C.
3. Do not create a duplicate text field, materialized view, trigger, data store,
   or background index task.

Done: upgrade/downgrade succeeds and product writes need no new code.

### Task 3: Implement Tenant-Scoped Catalog Lexical Reader

Behavior: database returns only active-tenant matching documents in deterministic
snapshot/keyset order.

Files: catalog persistence repository and lexical persistence tests.

Red:
1. Persist interleaved Northstar and Acme products.
2. Test title/brand match, identifier match, null field, equal rank, second page,
   snapshot exclusion after update, and zero foreign rows.
3. Run python -m pytest tests/integration/persistence -q -k lexical.

Green:
1. Implement tenant predicate, updated_at <= asOf, plainto_tsquery, weighted
   document match, ts_rank_cd, matched-field calculation, and limit plus one.
2. Apply exact keyset: rank < cursorRank OR rank = cursorRank AND id > cursorId.
3. Sort rank descending then ID ascending.
4. Execute all predicates in one SQL statement before records return.

Done: no unscoped product search method exists.

### Task 4: Implement Retrieval Query, Configuration, and Cursor

Behavior: retrieval converts a valid customer query into versioned lexical search
results and rejects unsafe/ambiguous input.

Files: add retrieval application DTOs, contracts, cursors, use cases, lexical
domain configuration, and unit retrieval tests.

Red:
1. Test lexical_postgres_fts_v1 creation, blank rejection, malformed cursor,
   query-hash mismatch, positions, matched evidence, and score-not-confidence.
2. Run python -m pytest tests/unit/retrieval -q.

Green:
1. Add immutable request/result DTOs, configuration value object, cursor codec,
   and SearchProducts use case.
2. Normalize only whitespace and trim. Preserve submitted query for display.
3. Bind cursor by SHA-256 of normalized query plus configuration ID.
4. Call only CatalogLexicalDocumentReader.

Done: retrieval owns query behavior/configuration/evidence; catalog owns records.

### Task 5: Expose Tenant-Safe Search API

Behavior: authorized tenant user gets lexical results; invalid and unauthorized
requests get safe documented responses.

Files: add API search route/schema, retrieval wiring, main router registration,
and integration API search tests.

Red:
1. Test authorized result, zero result, blank 422, invalid cursor 422,
   unauthenticated 401, denied 403, and Northstar/Acme isolation.
2. Run python -m pytest tests/integration/api/test_search_routes.py -q.

Green:
1. Add GET /search/products requiring catalog.product:read.
2. Route calls one SearchProducts use case and returns documented fields.
3. Map only declared errors to safe JSON codes.
4. Do not accept tenant ID/mode from browser and do not leak parse/database data.

Done: route has no repository/model access and tenant authority stays server-side.

### Task 6: Build Typed Search Feature State

Behavior: browser UI has deterministic typed state before presentation markup.

Files: add features/search API adapter, view model, local state, and tests.

Red:
1. Test decoder and idle, loading, ready, zero, denied, blocking error states.
2. Test changed-query/paging refresh preserve old results.
3. Test cursor restart, 401 redirect intent, and tenant reset.
4. Run npm --prefix apps/web exec tsx --test src/features/search/tests/search.test.ts.

Green:
1. Use lib/api-client only.
2. Decode API responses before presentation.
3. Keep generation, abort controller, last-success query/cursor, requested cursor,
   and transient error feature-local.
4. Model initial error separately from refresh failure.

Done: no JSX is written before state tests are green.

### Task 7: Implement Search UI and Evidence

Behavior: user submits search and understands lexical result evidence.

Files: add SearchWorkspace, SearchResultsTable, SearchEvidence components;
replace app search page with feature composition; extend feature tests.

Red:
1. Test idle sends no request, valid submit, pending preservation, zero, retry,
   next-page success/failure, result detail link, config/evidence labels, and no
   confidence wording.
2. Run focused search feature test.

Green:
1. Render form, explicit submit, non-blocking indicator, ranked table, matched
   fields, source import/row, and product detail links.
2. Update query/cursor URL only after success.
3. Use presentational shared primitives only; no search logic in app route.

Done: no flicker/stale response, no decorative metric cards, no overclaim.

### Task 8: Customer UI Acceptance

Behavior: customer searches real M3-imported data and another tenant cannot
retrieve that evidence.

Files: add Playwright full-stack search workflow only.

Red:
1. UI test signs in, creates or uses valid M3 import through UI, searches known
   title and identifier, opens product detail, then signs into other tenant and
   sees query/product unavailable.
2. Run named Playwright test and record missing search workflow failure.

Green:
1. Satisfy only Tasks 1 through 7; no test endpoint, direct database setup,
   browser-storage fixture, or alternate authentication path.
2. Run desktop/mobile after data loads.
3. Feature tests prove transport failure; manual UI validation observes idle,
   pending, ready, zero result, paging, evidence detail, and tenant isolation.

Done: report every observed UI state, success/zero outcome, desktop/mobile
observations, and exact isolation result.

## Required Verification

    python -m pytest tests/unit/catalog tests/unit/retrieval tests/integration/api/test_search_routes.py tests/integration/persistence -q
    npm --prefix apps/web run test
    npm --prefix apps/web run typecheck
    npm --prefix apps/web run build
    npx playwright test --config apps/web/playwright.full-stack.config.ts search-workflow.spec.ts
    python tools/architecture/check_boundaries.py
    git diff --check

The M4-02 PR must name affected catalog public contract, retrieval, and search
feature; architecture/ADR basis; red-green evidence; tenant-isolation result;
desktop/mobile observations; and explicitly state that no Qdrant, worker,
mutation, audit write, evaluation run, or ADR was added.
