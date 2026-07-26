---
name: commerce-engineering-discipline
description: Enforce evidence-first, approval-gated engineering behavior for every request in the commerce AI platform repository. Use before interpreting any user request, including follow-ups, questions, reviews, planning, implementation, testing, and GitHub work.
---

# Commerce Engineering Discipline

Apply this skill to every new user request in this repository. It governs whether work may begin; it supplements the architecture, TDD, and UX skills.

## Explicit Approval Gate

- A question, observation, screenshot, or request for explanation receives an answer only. Do not inspect files, run commands, edit, test, commit, push, create or merge a PR, or change issue state.
- Act only when the user explicitly names the action. Permission is limited to that action and its necessary verification.
- Do not infer permission from earlier turns, an open branch, prior work, or apparent urgency.
- Treat `review`, `inspect`, `analyze`, `implement`, `fix`, `test`, `commit`, `push`, `create PR`, and `merge` as distinct approvals. Do not perform an unrequested one.
- If facts are needed to answer accurately, state what is unknown and request permission to investigate.

## Evidence and Root Cause

- Establish facts from the relevant code, configuration, tests, logs, runtime output, documentation, or primary external source before reaching a conclusion.
- Separate observed facts, the demonstrated root cause, and any remaining unknowns.
- Do not make assumptions, guesses, or unstated inferences to fill missing evidence.
- Fix the demonstrated root cause with the smallest durable, architecture-compliant change. Do not patch a symptom while leaving its cause unaddressed.

## No Workarounds

- Do not add, recommend as a solution, or silently rely on a workaround, shortcut, temporary bypass, fallback, mock-only path, manual exception, or scope reduction without explicit user approval.
- If a durable solution needs a missing decision, dependency, architecture rule, or prerequisite user flow, stop and state the exact decision or prerequisite needed.

## Customer Validation

- Every implementation plan and PR must identify a customer-facing acceptance path: starting screen, UI-only actions, visible success outcome, error outcome, and prerequisites.
- Do not call backend, API, CLI, fixture, or developer-tool validation customer-testable.
- When the required customer UI or workflow does not exist, state that the work is not customer-testable and make the missing user-facing capability an explicit dependency.

## Before Acting

When explicit approval exists, state concisely:

1. The approved action and its limits.
2. The evidence to gather or the behavior to change.
3. The customer-facing acceptance path, or the missing prerequisite that prevents one.

Then follow the applicable architecture, TDD, and UX skills. Higher-priority system, developer, and repository instructions still apply.
