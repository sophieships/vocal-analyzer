// The Practice drivers of the Progress / Practice render harness (surface_render.mjs):
// seed a take's state for the post-Stop recap, or drive realtime packets
// through the live path. Both read practiceTestHooks, which practice.ts
// exports and tests/web_golden/app-entry.ts re-exports.

// Seed the practice take's state and drive the real finishSession, so the
// post-Stop recap renders from data exactly as a live Stop would — minus
// the un-unit-testable live-mic streaming. Reads practiceTestHooks, which
// practice.ts exports and tests/web_golden/app-entry.ts re-exports.
export async function renderPracticeSummary(window, seed) {
  const hooks = window.vaTestModules.practiceTestHooks;
  if (!hooks || typeof hooks.finishSession !== 'function' || !hooks.state) {
    throw new Error(
      'window.vaTestModules.practiceTestHooks is not exposed — check that ' +
        'practice.ts still exports practiceTestHooks with { finishSession, state } ' +
        'and that tests/web_golden/app-entry.ts re-exports it.'
    );
  }
  const state = hooks.state;
  // The take's samples and tallies that finishSession + L.summarize read.
  state.pitchSamples = seed.pitchSamples || [];
  state.dispersionSamples = seed.dispersionSamples || [];
  // "target" present-but-null = explicit band-less (tracking-only) profile.
  state.target = 'target' in seed ? seed.target : { low: 165, high: 255 };
  state.resonanceTarget = seed.resonanceTarget || null;
  state.targetLoaded = true;
  // finishSession derives duration from startMs and the Stop time (and reports
  // 0:00 when startMs is falsy — the drop-before-start branch). Use a fixed
  // non-zero base so a seeded durationSeconds maps to a real clock value.
  const START_BASE_MS = 1_000_000;
  state.startMs = START_BASE_MS;
  state.voicedS = seed.voicedSeconds || 0;
  state.pitchScoredS =
    seed.pitchScoredSeconds != null ? seed.pitchScoredSeconds : seed.voicedSeconds || 0;
  state.inTargetS = seed.inTargetSeconds || 0;
  // Pitch through the take: one slot per packet across the take's length.
  state.takeTrace = seed.takeTrace || seed.pitchSamples || [];
  state.audioS = seed.durationSeconds || 0;
  state.exercise = seed.exercise || '';
  state.exercisesById = seed.exercisesById || {};
  await hooks.freezeTake();
  await revealOnRequest(
    hooks,
    hooks.finishSession({
      stoppedAtMs: START_BASE_MS + (seed.durationSeconds || 0) * 1000,
      heldJobId: seed.heldJobId || null,
    }),
    seed
  );
}

// Waits for finishSession (a take with no voice is discarded first). `reveal: true` then shows the
// recap's numbers with Skip rating; the numbers are not in the DOM before that.
async function revealOnRequest(hooks, finished, seed) {
  await finished;
  if (!seed.reveal) return;
  hooks.ui.skipRatingBtn.click();
  for (let i = 0; i < 20; i++) await new Promise(setImmediate);
}

// Drive a sequence of realtime packets through the live handlePacket path, so
// the tallies/session-stat DOM update exactly as a live take would — used to
// prove stats accumulate under a faded feedback mode (glance/blind) without any
// microphone. Skips finishSession: this is the *live* half, not the recap.
export async function drivePracticePackets(window, seed) {
  const hooks = window.vaTestModules.practiceTestHooks;
  if (!hooks || typeof hooks.handlePacket !== 'function' || !hooks.state) {
    throw new Error(
      'window.vaTestModules.practiceTestHooks.handlePacket is not exposed — practice.ts ' +
        'must export practiceTestHooks with { handlePacket, state }.'
    );
  }
  const state = hooks.state;
  // "target" present-but-null means an explicit band-less (tracking-only)
  // profile — distinct from absent, which seeds the default band.
  state.target = 'target' in seed ? seed.target : { low: 165, high: 255 };
  state.resonanceTarget = seed.resonanceTarget || null;
  state.targetLoaded = true;
  // Arm an exercise the way a user would — pick it in the (free-mode)
  // transport select — BEFORE the take goes live: the change handler runs
  // setupExerciseContour, and it refuses picks once a take is running.
  if (seed.exercise) {
    const select = window.document.querySelector(
      '#practice-view select.va-exercise-picker__select'
    );
    if (!select) throw new Error('practice exercise select not found for seed.exercise');
    select.value = seed.exercise;
    select.dispatchEvent(new window.Event('change', { bubbles: true }));
  }
  // Mark the take live so renderLive paints the packets (it paints nothing
  // while no take runs) — but only when there are packets to drive: an EMPTY packets seed
  // means "the idle surface", which interaction scenarios (post-paint clicks
  // on the guided-session controls) need unlocked, not mid-take.
  if ((seed.packets || []).length) {
    hooks.seedRunning();
    state.startMs = 1_000_000;
    // Freeze the scoring bands and their provenance exactly as start() does:
    // every consumer reads the take's frozen pair through takeBands(), and
    // scenarios that mutate the live bands mid-stream (see midStream below)
    // pin that the frozen pair keeps governing scoring AND display.
    await hooks.freezeTake();
  }
  (seed.packets || []).forEach((packet, index) => {
    // Optional mid-stream target refresh: after `afterPackets` packets,
    // mutate the LIVE state exactly as loadTarget's resolution does
    // (activate() fires one on every revisit, so this can land inside any
    // take) — including its aside re-render, so scenarios can pin that the
    // frozen provenance keeps governing what the user sees.
    if (seed.midStream && index === seed.midStream.afterPackets) {
      if ('target' in seed.midStream) state.target = seed.midStream.target;
      if ('resonanceTarget' in seed.midStream)
        state.resonanceTarget = seed.midStream.resonanceTarget;
      if ('targetLoadFailed' in seed.midStream)
        state.targetLoadFailed = seed.midStream.targetLoadFailed;
      if (typeof hooks.renderGoalBand === 'function') hooks.renderGoalBand();
    }
    hooks.handlePacket(packet);
  });
  // Optional: finish the take so the recap renders from the live-driven
  // tallies (renderPracticeSummary seeds state directly instead; this path
  // is for scenarios where the drive itself is the subject).
  if (seed.finish) {
    const finished = hooks.finishSession({
      stoppedAtMs: state.startMs + (seed.durationSeconds || 0) * 1000,
    });
    if (seed.expectedSummary) {
      for (const [key, expected] of Object.entries(seed.expectedSummary)) {
        if (state.lastSummary[key] !== expected)
          throw new Error(key + ': ' + state.lastSummary[key] + ' != ' + expected);
      }
    }
    await revealOnRequest(hooks, finished, seed);
  }
}
