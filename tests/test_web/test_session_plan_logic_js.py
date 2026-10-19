"""Node-driven unit tests for session-plan-logic.ts (the guided-ladder math).

Covers plan normalization, the per-visit stage state machine (advance / select
/ switch-to-free / completion), and the pure stageStatus helper — without a DOM.
Skips without node.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

SESSION_PLAN_JS = Path("web/app/session-plan-logic.ts")

HARNESS = r"""
const fs = require('fs');
const vm = require('vm');
const assert = require('assert');
const [p] = process.argv.slice(2);
global.window = undefined;
const SP = require(require('path').resolve(p));

function plan() {
  return {
    plan_id: 'guided-bright',
    title: 'Bright & steady',
    rationale: 'leans brighter',
    stages: [
      { exercise_id: 'sovte-warmup', stage_kind: 'warmup', title: 'Warmup', duration_s: 120 },
      { exercise_id: 'resonance-target', stage_kind: 'drill', title: 'Drill', duration_s: 180 },
      { exercise_id: 'phrase-read', stage_kind: 'phrase', title: 'Phrase', duration_s: 120 },
      { exercise_id: 'carryover-prompt', stage_kind: 'carryover', duration_s: 120 },
    ],
  };
}

// normalizePlan: tolerant of missing / malformed payloads
assert.strictEqual(SP.normalizePlan(null), null, 'null -> null');
assert.strictEqual(SP.normalizePlan({}), null, 'no stages -> null');
assert.strictEqual(SP.normalizePlan({ stages: [] }), null, 'empty stages -> null');
assert.strictEqual(SP.normalizePlan({ stages: [{}] }), null, 'stage without id dropped -> null');
const np = SP.normalizePlan(plan());
assert.strictEqual(np.planId, 'guided-bright');
assert.strictEqual(np.stages.length, 4);
assert.strictEqual(np.stages[0].exerciseId, 'sovte-warmup');
assert.strictEqual(np.stages[1].stageKind, 'drill');
assert.strictEqual(np.stages[0].durationS, 120);
// a stage missing stage_kind defaults to drill; missing duration -> null
const partial = SP.normalizePlan({ stages: [{ exercise_id: 'x' }] });
assert.strictEqual(partial.stages[0].stageKind, 'drill', 'missing stage_kind -> drill');
assert.strictEqual(partial.stages[0].durationS, null, 'missing duration -> null');
assert.strictEqual(partial.stages[0].title, 'x', 'missing title -> exercise id');

// stageStatus: done wins over active; active over upcoming
assert.strictEqual(SP.stageStatus(0, 1, { 0: true }), 'done', 'done set');
assert.strictEqual(SP.stageStatus(1, 1, {}), 'active', 'active index');
assert.strictEqual(SP.stageStatus(2, 1, {}), 'upcoming', 'later -> upcoming');

// createSessionMachine: boots in FREE mode — the guided session is opt-in
// (resume() steps into it), never the mode the user wakes up in.
const m = SP.createSessionMachine(SP.normalizePlan(plan()));
let v = m.view();
assert.strictEqual(v.free, true, 'boots in free practice');
assert.strictEqual(v.activeStage, null, 'no active stage before resume');
assert.strictEqual(v.complete, false);

// resume: enters the guided session on the first rung
v = m.resume();
assert.strictEqual(v.free, false, 'resume enters guided mode');
assert.strictEqual(v.activeIndex, 0, 'starts on the first rung');
assert.strictEqual(v.activeStage.exerciseId, 'sovte-warmup');
assert.strictEqual(v.stages[0].status, 'active');
assert.strictEqual(v.stages[1].status, 'upcoming');

// advance: marks the active rung done and moves to the next
v = m.advance();
assert.strictEqual(v.stages[0].status, 'done', 'first rung done after advance');
assert.strictEqual(v.activeIndex, 1, 'moved to the drill');
assert.strictEqual(v.activeStage.exerciseId, 'resonance-target');

// select: jump to an arbitrary rung
v = m.select(3);
assert.strictEqual(v.activeIndex, 3, 'jumped to carryover');
assert.strictEqual(v.activeStage.stageKind, 'carryover');

// completion needs every rung done — advancing all four in order completes it
// and leaves the active index on the last rung.
const seq = SP.createSessionMachine(SP.normalizePlan(plan()));
seq.resume();
seq.advance();
seq.advance();
seq.advance();
v = seq.advance();
assert.strictEqual(v.complete, true, 'all rungs done -> complete');
assert.strictEqual(v.activeIndex, 3, 'active stays on the last rung when complete');
assert.ok(v.stages.every((s) => s.status === 'done'), 'every rung reads done');
// a further advance is idempotent once complete
v = seq.advance();
assert.strictEqual(v.complete, true, 'advance past complete stays complete');

// advance skips over already-done rungs (never revisits earlier undone ones)
const skip = SP.createSessionMachine(SP.normalizePlan(plan()));
skip.resume();
skip.advance(); // rung 0 done, active -> 1
skip.advance(); // rung 1 done, active -> 2
skip.select(0); // jump back to the (done) warmup
let sv = skip.advance(); // re-doing rung 0: the scan must land on 2, not 1
assert.strictEqual(sv.activeIndex, 2, 'advance skips done rungs forward');
assert.strictEqual(sv.stages[1].status, 'done', 'rung 1 stays done');
assert.strictEqual(sv.stages[2].status, 'active', 'rung 2 is the next undone rung');

// switchToFree: escape hatch drops guided sequencing
const m2 = SP.createSessionMachine(SP.normalizePlan(plan()));
v = m2.switchToFree();
assert.strictEqual(v.free, true, 'free mode engaged');
assert.strictEqual(v.activeStage, null, 'no active stage in free mode');
assert.strictEqual(v.stages[0].status, 'upcoming', 'free mode clears active highlight');
// advance is a no-op in free mode
v = m2.advance();
assert.strictEqual(v.free, true, 'advance does not leave free mode');
// select re-engages guided mode
v = m2.select(2);
assert.strictEqual(v.free, false, 'selecting a rung resumes guided mode');
assert.strictEqual(v.activeIndex, 2);

// out-of-range select is ignored
v = m2.select(99);
assert.strictEqual(v.activeIndex, 2, 'out-of-range select ignored');

// done rungs STAY done in free mode — free masks only the active highlight.
// The entry pill's progress ("x/n done", "complete ✓") reads these statuses
// from free mode, so masking done there made finished work vanish the moment
// the user stepped out and left the pill's progress branches unreachable.
const fp = SP.createSessionMachine(SP.normalizePlan(plan()));
fp.resume();
fp.advance(); // rung 0 done
v = fp.switchToFree();
assert.strictEqual(v.stages[0].status, 'done', 'free mode keeps done rungs done');
assert.strictEqual(v.stages[1].status, 'upcoming', 'free mode masks the active highlight');
assert.strictEqual(
  v.stages.filter((s) => s.status === 'done').length, 1,
  'progress is countable from free mode');
fp.resume();
fp.advance();
fp.advance();
fp.advance(); // all four done
v = fp.switchToFree();
assert.ok(
  v.stages.every((s) => s.status === 'done'),
  'a finished session reads all-done from free mode');
assert.strictEqual(v.complete, true, 'completion survives stepping out to free');

// resume picks up where the session left off: the current rung if undone,
// else the first undone rung; with everything done it just leaves free mode.
const r = SP.createSessionMachine(SP.normalizePlan(plan()));
r.resume();
r.advance(); // rung 0 done, active -> 1
r.switchToFree();
v = r.resume();
assert.strictEqual(v.activeIndex, 1, 'resume keeps the in-progress rung');
r.select(0); // revisit the done warmup...
r.switchToFree();
v = r.resume(); // ...but resume lands on work that still needs doing
assert.strictEqual(v.activeIndex, 1, 'resume skips a done rung to the first undone');
r.advance();
r.advance();
r.advance(); // all four done
r.switchToFree();
v = r.resume();
assert.strictEqual(v.free, false, 'resume still leaves free mode when complete');
assert.strictEqual(v.complete, true, 'a fully-done session resumes as complete');

// resume on an inert (plan-less) machine is safe
const inert = SP.createSessionMachine(null);
v = inert.resume();
assert.strictEqual(v.activeStage, null, 'no stage to resume without a plan');

// resolveFeedbackMode / stageForcesBlind: carryover is ear-first, saved mode wins otherwise
assert.strictEqual(SP.stageForcesBlind('carryover'), true, 'carryover forces blind');
assert.strictEqual(SP.stageForcesBlind('drill'), false, 'a drill does not force blind');
assert.strictEqual(SP.stageForcesBlind(null), false, 'no stage does not force blind');
assert.strictEqual(SP.resolveFeedbackMode('glance', 'drill'), 'glance', 'saved mode wins');
assert.strictEqual(SP.resolveFeedbackMode('guide', 'carryover'), 'blind', 'carryover -> blind');
assert.strictEqual(SP.resolveFeedbackMode('blind', 'carryover'), 'blind', 'carryover stays blind');
assert.strictEqual(SP.resolveFeedbackMode('nonsense', 'drill'), 'guide', 'unknown -> guide');
assert.strictEqual(SP.resolveFeedbackMode(undefined, null), 'guide', 'absent -> guide');
assert.strictEqual(SP.resolveFeedbackMode('blind', 'drill', 'guide'), 'guide');
assert.strictEqual(SP.resolveFeedbackMode('guide', 'drill', 'blind'), 'blind');
assert.strictEqual(SP.resolveFeedbackMode('blind', 'carryover', 'guide'), 'guide');
assert.strictEqual(SP.resolveFeedbackMode('glance', 'drill', null), 'glance');
assert.strictEqual(SP.resolveFeedbackMode('blind', 'phrase', null), 'blind');
assert.strictEqual(SP.resolveFeedbackMode('guide', 'carryover', null), 'blind');
assert.deepStrictEqual(SP.FEEDBACK_MODES, ['guide', 'glance', 'blind'], 'mode vocab');

// a null plan yields an inert machine (no stages, advance safe)
const empty = SP.createSessionMachine(null);
v = empty.view();
assert.strictEqual(v.stages.length, 0);
assert.strictEqual(v.activeStage, null);
assert.strictEqual(empty.advance().complete, false, 'advance on empty plan is safe');

console.log('OK');
"""


@pytest.mark.requires_node
def test_session_plan_logic(tmp_path: Path) -> None:
    harness = tmp_path / "harness.cjs"
    harness.write_text(HARNESS, encoding="utf-8")
    result = subprocess.run(
        ["node", "--import", "tsx", str(harness), str(SESSION_PLAN_JS)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, f"node harness failed:\n{result.stdout}\n{result.stderr}"
    assert "OK" in result.stdout
