# 0011. Lifecycles are explicit state machines

Status: accepted, 2026-11-08. Deciders: Sophie (#1385, #1390). Scenarios: S3, S12, S6, S11, S5.

## Context

A survey of main at `5ccf82a2b` on 6 Nov 2026 found 77 implicit state machines in the web client and the
Python server. The survey's lanes rated 80 entries (three machines appear in two lanes): 5 high,
21 medium, 2 low-to-medium and 52 low. It ranked 28 hazards in them
(tracker #1385). Most hazards take one of five shapes:

- a lifecycle held in several copies: a job is followed by the upload queue (`web/app/upload-queue.ts:203`)
  and separately by the Recordings reading (`web/app/studio/app.ts:314`);
- an async result with no fence: two key changes start two `checkAuth()` calls and the older answer can
  land last (`web/app/settings-access-key.ts:40`);
- a cleanup that runs on only some exits: the reading's job follow is reset only on its load's success path
  (`web/app/studio/app.ts:127–128`), so a failed load keeps following an earlier re-analysis;
- a durable multi-step flow with no recovery at boot: nothing in `run_boot_sweeps`
  (`src/vocal_analyzer/web/app.py:326–335`) reads the restore journal
  (`src/vocal_analyzer/storage/restore_journal.py:22–23`), and a second `migrate --rebuild-index` deletes
  the backup of the original index (`src/vocal_analyzer/cli/migrate_cmd.py:63`);
- a guard that checks status alone: the watchdog's flip (`src/vocal_analyzer/storage/jobs.py:159–164`) and
  the status-guarded delete (`src/vocal_analyzer/storage/job_storage.py:180–190`) compare `status` and
  ignore `attempt`.

The Recordings reading controller shows the cost in one file. Seven module variables hold its state
(`web/app/studio/app.ts:39`, `:88–91`, `:393–395`), together with `data-studio-page`, a `hidden` class and
the URL hash; 28 sites write them, five other files drive them through callbacks, and 11 hazards sit in the
file. Each async path in it fences itself with its own generation counter or with none.

Two machines already follow a pure transition shape by hand: `createSessionMachine`
(`web/app/session-plan-logic.ts:47`) and `createSegmentMachine` (`web/app/practice/segments-logic.ts:15`).
The delete path already records its intent before acting: `JobStore.delete()` writes a `.delete-intent`
marker before its row commit, and the orphan sweep reclaims only a marked rowless directory
(`src/vocal_analyzer/storage/delete_intent.py:1–14`, `src/vocal_analyzer/storage/job_storage.py:316`).

## Decision

A lifecycle is written as an explicit state machine under these rules.

1. **State is one value.** In TypeScript it is a discriminated union; in Python, a status with a typed
   payload. A combination that should not exist cannot be written down.
2. **One pure function computes the next state:** `step(state, event) → state`. Every input is an event:
   a user action, a route change, a server or worker message, a timer, an async result. An event that
   means nothing in the current state returns the same state.
3. **Async work belongs to the state that started it.** Entering a state gets an `AbortSignal`, and
   leaving the state aborts it. Results come back as events through a `dispatch` that does nothing once the
   signal is aborted. Cleanup (detaching audio, stopping a job watch, closing editing) listens for the
   abort. This replaces hand-written generation counters and load tokens.
4. **The DOM is output only; the URL is also an input.** Rendering subscribes to the state, and no code
   reads `data-*` attributes or `hidden` back to decide behavior. A route change is an event, and every
   way of opening a reading navigates to `#recordings/<id>`.
5. **Each lifecycle has one copy on each side of a boundary.** On the client, the upload queue's job map is
   the only caller of `watchJob`. It keeps the last `(status, attempt, phase)` for each job, ignores events
   from an older attempt, and every other surface subscribes to it.
6. **Durable transitions are compare-and-set against a declared edge table.**
   `src/vocal_analyzer/storage/job_rows.py` lists the allowed `from → to` status edges. One
   `JobStore.advance(job_id, expect=(status, attempt), to=..., **fields)` runs
   `UPDATE … WHERE id = ? AND status = ? AND attempt = ?` under `BEGIN IMMEDIATE` and refuses an edge the table does not list. `JobStore.update()` stops accepting `status`, so mypy finds
   every caller that changes status outside `advance`. `docs/design/job-lifecycle.md` takes its diagram
   from the table.
7. **Multi-step durable work records its intent first, and a boot sweep finishes or undoes it.** The
   delete-intent path is the model. `run_boot_sweeps` runs one registry of idempotent reconcilers.
   - Restore records the text each settings file will get before writing it, and boot rolls back an
     `applying` journal.
   - A re-run job records the source it replaces, and boot finishes the replacement for a finished re-run
     whose source is still there.
   - An index rebuild that was stopped partway puts every `jobs.db*.bak` back and then runs to completion
     (Sophie, 7 Nov 2026, #1395). It never overwrites a `.bak`, and it refuses to start while a server holds
     the data root's lock or while a `.bak` cannot be put back.
8. **Tests drive generated event sequences and check invariants after each step.** Python uses
   Hypothesis's `RuleBasedStateMachine` (Hypothesis 6.138, `pyproject.toml:161`), which can drive the real
   `JobStore` on a temporary SQLite file. TypeScript uses fast-check. The sequences include late async
   results, duplicate terminal messages, disconnects and timer expiries. Example invariants: the recording on
   screen, the URL id and the Re-analyze target are the same id; a take has exactly one terminal outcome; no
   job is deleted while the worker it was handed to is current.

Rules 1–3 are carried on the client by one small runtime, `createMachine({initial, step, scopes, enter})` in
`web/app/shared/machine.ts` (#1391). `scopes(state)` names a state's effect scopes, outermost first, so an
inner state's effects (a re-analysis) can end while the outer ones (the recording's audio) keep running. The
reading controller (#1401) replaced the first version's `same(a, b)` with it and updated the access-key
check and the take machine (#1414) in the same PR, as the first version allowed (Sophie, 7 Nov 2026).
Rules 5–7 are conventions; rule 8 is how all of them are tested.

ESLint requires browser factories named `create…Machine` to call the shared `createMachine`
import. It also reports captured variables that different handlers assign distinct string
literals to, or assign opposing flags to when those flags control branches across handlers.
`web/legacy-lifecycles.txt` lists the surveyed browser sites exempt from the captured-variable
rule. The session and segment factories also have exemptions by name. When migrating a listed
site, delete its entry and lower `web_legacy_lifecycles` with `make metrics-baseline` in the same
commit.

**Scope.**

- The rules apply to new lifecycle code and to lifecycle code changed to fix a hazard.
- The machines the survey rated low stay as they are until a change touches them for another reason.
- `createSessionMachine` and `createSegmentMachine` already follow rules 1 and 2; they move to the helper
  when next changed.
- The rules cover lifecycles inside one runtime. Job transition rules shared between the installed server
  and the browser adapter stay with #1259. The ADR sits under the architecture tracker #1027.

Reasons:

- The hazards recur in a few shapes across many machines, so one convention removes a shape everywhere it is
  applied, where a local fix removes one instance.
- A signal per state fences every async result and runs every exit's cleanup without per-site code.
- A pure `step` can be tested by generated sequences without a browser or a server. Each hazard needs a
  specific interleaving, which example tests rarely reach.
- Compare-and-set on `(status, attempt)` makes a stale writer's transition fail, where a status-only guard
  lets it through.

## Alternatives considered

- XState. Rejected: these lifecycles have no nested or parallel states except possibly the live take, the
  app uses no framework, and the browser build ships offline, so a dependency adds bundle size for features
  no machine uses. A helper of about 40 lines carries rules 1–3.
- Keep fixing each hazard locally. Rejected: the same five shapes recur across 77 machines, and each local
  fix brings its own fence or flag, as the seven variables in `studio/app.ts` show.
- Rule 7 as first written: refuse to rebuild the index while a `.bak` exists. Rejected on #1395: a refusal
  leaves the person with no command that finishes the rebuild, and putting the `.bak` back restores what the
  refusal protects before the rebuild completes.

## Scenario scoring

| S1 | S2 | S3 | S4 | S5 | S6 | S7 | S8 | S9 | S10 | S11 | S12 | S13 | S14 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 0 | + | 0 | + | + | 0 | 0 | 0 | 0 | + | + | 0 | 0 |

S3 and S12 gain from rules 6 and 7: a stale writer's status change fails, and a restore, re-run or rebuild
stopped by a crash is finished or undone at boot. S6 gains from rule 5: one job watcher on the client and
one status writer on the server, so a change to job handling touches one place per side. S11 gains because
`step` is pure and testable without I/O. S5 gains because a machine's states and events are named in one
type that a reader can find. S4 is unchanged: the ADR changes one runtime at a time and leaves shared
transition rules to #1259.

## Sensitivity and tradeoff points

Sensitivity: rule 3 holds only if every effect takes the state's signal. An effect that ignores it (a
`fetch` without `signal`, an event listener added without `{signal}`) brings back the late-result hazard;
rule 8's generated sequences are what find it. Tradeoff: the `scopes(state)` names decide whether a new
value re-enters a state; too coarse keeps a stale effect running, too fine restarts a load on every data
change.

## Risks and non-risks

Risk: migrations run one machine at a time, so old and new styles coexist for a long period. Mitigation:
the point fixes filed before the migrations keep their regression tests, and each migration keeps those
tests passing.
Risk: the helper's API changes under #1401 after other callers exist. Mitigation: the helper stays small,
and the PR that changes it updates its callers.
Non-risk: stored data. Rule 6 changes how status is written; the `JobStatus` values
(`src/vocal_analyzer/storage/job_rows.py:19`) and the job blob `SCHEMA_VERSION` stay.
Non-risk: the offline browser build. The helper adds no runtime dependency; fast-check is a dev dependency.

## Assumptions

The lifecycles in scope need no nested or parallel states, apart from the live take, which #1414 models.
Every async API the machines call accepts an `AbortSignal` or can be wrapped so its result is dropped after
the abort.

## Falsifiable prediction

After #1401, `web/app/studio/app.ts` holds none of the seven variables, no code under `web/app/studio/`
reads `data-studio-page` or a `hidden` class to decide behavior, and the generated-sequence test
`tests/test_web/reading-machine.test.ts` finds no sequence that breaks "the recording on screen, the URL id
and the Re-analyze target are the same id". After #1399, no code outside `JobStore.advance` writes a job's
status, and a Hypothesis `RuleBasedStateMachine` over the real `JobStore` finds no sequence that reaches an
edge the table does not list. Every regression test the point fixes under #1385 added still passes after
each migration. A migrated machine that breaks its invariant under generated sequences, or a point fix's
regression test that fails after a migration, falsifies the claim that the rules remove those hazards.

## Revisit trigger

A lifecycle that needs nested or parallel states beyond the live take, which would make XState or a
hierarchical helper worth its cost; or #1259 deciding that job transitions are shared between the two
runtimes, which would move rule 6's edge table to a place both adapters read.

## Evidence

`web/app/studio/app.ts:39, 88–91, 127–128, 314, 393–395`; `web/app/upload-queue.ts:69, 203`;
`web/app/settings-access-key.ts:26–50`; `web/app/session-plan-logic.ts:47`;
`web/app/practice/segments-logic.ts:15`; `src/vocal_analyzer/web/app.py:326–335`;
`src/vocal_analyzer/storage/restore_journal.py:22–23`; `src/vocal_analyzer/storage/job_rows.py:19`;
`src/vocal_analyzer/storage/jobs.py:159–164`; `src/vocal_analyzer/storage/job_storage.py:180–190, 237, 316`;
`src/vocal_analyzer/storage/delete_intent.py:1–14`;
`src/vocal_analyzer/cli/migrate_cmd.py:55–66`; `pyproject.toml:161`; survey and design rules 1–8 in
`2026-11-06-implicit-state-machines/README.md` and `recommendation.md`;
tracker #1385 (decisions 6 and 8); #1391; #1395; #1401.
