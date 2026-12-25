# ADR-0011: Model client and durable lifecycles as explicit state machines

**Status:** Accepted

## Problem

Implicit lifecycles scattered across mutable flags, DOM attributes, ad-hoc generation counters, and status-only database guards repeatedly produced five classes of defects: duplicated job-watching lifecycles, unfenced late async responses, missing cleanup on error exits, non-recoverable multi-step disk writes after crashes, and stale worker writes overwriting newer attempts.

## Decision

New lifecycle code and lifecycle code modified to fix a hazard follow eight rules:

1. **Single state value:** Represent state as a discriminated union (TypeScript) or status plus typed payload (Python) so invalid combinations are unrepresentable.
2. **Pure transition function:** Compute next state via `step(state, event) -> state`, handling every user action, route change, message, timer, and async result as an explicit event; irrelevant events return the current state unchanged.
3. **State-owned async effects via `AbortSignal`:** Entering a state creates an `AbortSignal` aborted on exit; async completions dispatch through a guard that drops events after abort, and cleanup (detaching audio, stopping watches, closing editors) listens to the signal. On the client, `web/app/shared/machine.ts:createMachine({initial, step, scopes, enter})` implements rules 1–3, with `scopes(state)` naming nested effect scopes outermost first.
4. **DOM is output only; URL is an input:** Rendering subscribes to state; logic never reads `data-*` attributes or `hidden` classes to choose behavior. Route changes arrive as events, and every path opening a reading navigates to `#recordings/<id>`.
5. **One lifecycle copy per runtime boundary:** On the client, the upload queue's job map is the sole caller of `watchJob`, tracking `(status, attempt, phase)` and ignoring older attempts while other surfaces subscribe.
6. **Compare-and-set durable transitions:** `src/vocal_analyzer/storage/job_rows.py` declares all legal `from -> to` status edges (`scripts/dump_job_edges.py` generates the diagram in [`docs/design/job-lifecycle.md`](../design/job-lifecycle.md)). `JobStore.advance(job_id, expect=(status, attempt), to=..., **fields)` executes `UPDATE ... WHERE id = ? AND status = ? AND attempt = ?` under `BEGIN IMMEDIATE` and rejects undeclared edges; `JobStore.update()` does not accept `status`.
7. **Intent-first durable flows with boot reconcilers:** Multi-step disk operations record intent before mutating, and `run_boot_sweeps` runs idempotent reconcilers at startup:
   - Delete writes `.delete-intent` before committing row removal; orphan sweep reclaims only marked rowless directories.
   - Restore journals target settings before writing; boot rolls back an `applying` journal.
   - Reruns record `rerun_of` / `replaced_source`; boot completes interrupted replacements ([ADR 0004](0004-provenance-stamp.md)).
   - Index rebuild restores any existing `jobs.db*.bak` before completing (never overwriting a `.bak` and refusing to run while a server holds the data-root lock).
8. **Property-based transition tests:** Python uses Hypothesis `RuleBasedStateMachine` over real SQLite `JobStore` instances; TypeScript uses `fast-check` over pure `step` functions, injecting late async responses, duplicate terminal events, disconnects, and timeouts.

**Static enforcement:** ESLint requires `create*Machine` factories in `web/app/` to build on `createMachine` and rejects hand-rolled multi-handler flag lifecycles. `eslint-suppressions.json` holds the count of existing sites per file, so a new site in any file fails. Migrating a site ESLint reports runs `node_modules/.bin/eslint --prune-suppressions web/app`, which lowers its count; migrating the last lifecycle of a `web/legacy-lifecycles.txt` entry deletes the entry. Either lowers `web.implicit_lifecycle_sites` or `web_legacy_lifecycles` via `make metrics-baseline` in the same commit.

## Rejected options

- **Adopting XState:** Rejected because the app uses no UI framework, ships offline in the browser, and has minimal nested/parallel state needs; a ~40-line `createMachine` helper covers rules 1–3 with zero runtime dependency.
- **Fixing hazards locally with per-site flags and counters:** Rejected because the same five failure modes recurred across dozens of controllers.
- **Refusing `migrate --rebuild-index` whenever a `.bak` file exists:** Rejected because an interrupted rebuild would leave the user with no command to recover; restoring `.bak` first preserves safety while remaining recoverable.

## Verification

`make web-lint` enforces `require-machine-factory` and `no-implicit-lifecycle`; `make check-contracts` checks the generated job-edge diagram; Hypothesis and `fast-check` suites (`tests/test_web/reading-machine.test.ts`, `tests/test_storage/`) assert transition invariants under generated event sequences.

## Revisit trigger

Complex hierarchical or parallel client lifecycles outgrowing `createMachine`, or measured divergence between installed and browser job-transition rules justifying a single cross-runtime state table.
