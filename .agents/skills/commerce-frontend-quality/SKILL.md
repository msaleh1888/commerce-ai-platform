---
name: commerce-frontend-quality
description: Enforce deterministic, customer-observed quality gates for every visible frontend behavior in the commerce AI platform. Use for every frontend implementation, bug fix, refactor, review, or UI workflow change.
---

# Commerce Frontend Quality

Use this skill with the engineering-discipline, architecture, TDD, and product-UX skills whenever a change can alter what a customer sees, does, or experiences in the browser.

## Mandatory Two-Step Approval

An instruction to implement, fix, or change visible frontend behavior authorizes **analysis only** first. Do not edit production code, tests, styles, configuration, or fixtures in that first response.

The analysis-only response MUST state:

1. Customer goal and starting screen.
2. Exact UI states and every transition between them.
3. For each state: visible content, available controls, and blocking or non-blocking status.
4. Success, empty, permission-denied, partial-success, failure, retry, navigation, and cancellation outcomes that apply.
5. Customer-only acceptance path: UI actions, visible success result, and visible failure result.
6. Desktop and mobile validation needed.

Stop after the analysis-only response. Production edits require a later explicit user approval.

## State Integrity Rules

- Model initial load, user submission, background refresh, and error as distinct states. Do not use one generic loading state for different user experiences.
- A non-blocking update MUST preserve the last successful content, selection, scroll-relevant context, and usable controls unless the customer explicitly requested replacement.
- A refresh or poll MUST expose a small non-blocking progress signal. It MUST NOT blank, replace, or hide valid content.
- A refresh failure with existing valid content MUST preserve that content and present a non-blocking failure plus retry affordance. A blocking error is permitted only when no usable content exists.
- A terminal workflow state MUST stop polling, timers, subscriptions, and repeated requests.
- A new request MUST not let a stale response overwrite a newer selection or action result.
- A pending mutation MUST prevent duplicate effective submission and give the customer a clear outcome.
- Browser state MUST NOT claim durable success, authorization, or catalog mutation without the corresponding server-confirmed result.

## Frontend Boundary Rules

- Routes and layouts compose feature entry points only.
- Features own API clients, view models, hooks, interaction state, components, and feature tests.
- Shared UI primitives remain presentational and accessible.
- Do not add an ad hoc state pattern when an approved feature pattern exists. Missing pattern: stop with `Decision needed before implementation`.

## Required Behavior Proofs

For every changed customer workflow, define proofs for the applicable state transitions before implementation. These are feature behavior tests, not bug-specific regression tests.

- Initial load and ready result.
- Empty, permission-denied, partial-success, and blocking failure where applicable.
- User action pending, confirmed success, and failure.
- Background refresh/polling preservation and refresh failure preservation where applicable.
- Retry, cancellation, selection change, navigation, and terminal-state cleanup where applicable.
- Responsive intent at desktop `1440x1024` and mobile `390x844`.

Tests MUST assert observable state or interaction behavior. Do not substitute snapshots, CSS-string checks, fixture internals, or private helpers for behavior proof.

## Required Browser Validation

Before completion, manually run the complete customer flow through the UI. API, CLI, fixtures, devtools, and direct database changes are not customer validation.

Observe and report:

1. Starting screen and initial state.
2. Each changed loading, pending, refresh, or polling state.
3. Success and failure outcomes.
4. At least two refresh cycles for polling behavior, confirming no visible content disappearance or flicker.
5. Desktop and mobile results, including overflow, overlap, clipped content, inaccessible controls, and primary-action reachability.

If the required customer entry point, authentication flow, or UI dependency does not exist, stop and state that the workflow is not customer-testable. Do not replace it with an API or developer-only path.

## Completion Gate

Do not declare frontend work complete unless the report contains:

- The approved UI state-transition contract.
- Automated behavior proofs run and their results.
- Exact customer UI path exercised.
- Browser observations for initial, changed transient, success, and failure states.
- Desktop and mobile observations.
- Any missing prerequisite, decision, or unresolved visual defect.

No exception is allowed for apparently small visible changes.
