/*
 * Pure logic for the Practice surface's guided session ladder — the stage
 * state machine and feedback-mode resolution (recap aggregation lives in
 * practice-logic.js). Kept out of practice.js so it is node-testable without
 * a DOM (like practice-logic.js / descriptors.js). Attaches to window in the
 * browser, globalThis under Node.
 *
 * Plan progress is per-visit and never persisted server-side: the machine holds
 * it in memory only. The server contributes the ordered plan (session_plan on
 * GET /api/v1/exercises); which rung you are on is a client concern.
 */
(function (root) {
  "use strict";

  var STAGE_STATUS = { DONE: "done", ACTIVE: "active", UPCOMING: "upcoming" };
  // Self-controlled feedback fading (mirrors the server FEEDBACK_MODES vocab).
  var FEEDBACK_MODES = ["guide", "glance", "blind"];
  var DEFAULT_FEEDBACK_MODE = "guide";

  // Normalize a raw session_plan payload (from the exercises endpoint) into a
  // safe internal plan, tolerating a missing/empty/malformed payload (-> null,
  // which the surface reads as "no guided ladder, free practice only"). An
  // older server's plan-less response lands on null by construction.
  function normalizePlan(payload) {
    if (!payload || typeof payload !== "object") return null;
    var rawStages = Array.isArray(payload.stages) ? payload.stages : [];
    var stages = [];
    rawStages.forEach(function (s) {
      if (!s || typeof s.exercise_id !== "string" || !s.exercise_id) return;
      stages.push({
        exerciseId: s.exercise_id,
        stageKind: typeof s.stage_kind === "string" && s.stage_kind ? s.stage_kind : "drill",
        title: typeof s.title === "string" && s.title ? s.title : s.exercise_id,
        durationS:
          typeof s.duration_s === "number" && isFinite(s.duration_s) ? s.duration_s : null,
      });
    });
    if (!stages.length) return null;
    return {
      planId: typeof payload.plan_id === "string" ? payload.plan_id : "",
      title: typeof payload.title === "string" ? payload.title : "",
      rationale: typeof payload.rationale === "string" ? payload.rationale : "",
      stages: stages,
    };
  }

  // Pure status of stage `index` given the active index and a done lookup.
  function stageStatus(index, activeIndex, doneSet) {
    if (doneSet && doneSet[index]) return STAGE_STATUS.DONE;
    if (index === activeIndex) return STAGE_STATUS.ACTIVE;
    return STAGE_STATUS.UPCOMING;
  }

  // A carryover stage is reviewed by ear only — the live gauges are forced off
  // regardless of the saved feedback mode (the recap still shows the numbers).
  function stageForcesBlind(stageKind) {
    return stageKind === "carryover";
  }

  // Effective feedback mode for the active stage: a carryover stage forces
  // "blind"; otherwise the saved surface preference wins, falling back to the
  // guide default for an unknown/absent value. Pure — inputs only.
  function resolveFeedbackMode(savedMode, stageKind) {
    if (stageForcesBlind(stageKind)) return "blind";
    return FEEDBACK_MODES.indexOf(savedMode) !== -1 ? savedMode : DEFAULT_FEEDBACK_MODE;
  }

  // A per-visit stage machine over a normalized plan. No DOM, no time, no
  // persistence — deterministic given its method calls, so it unit-tests as a
  // plain sequence of advance()/select() with view() assertions.
  function createSessionMachine(plan) {
    var stages = (plan && plan.stages) || [];
    var activeIndex = stages.length ? 0 : -1;
    var done = {}; // index -> true once its take is saved/discarded
    // Free practice is the resting state: the guided session is something the
    // user steps INTO (resume()/select()) and back out of (switchToFree()),
    // never a mode they wake up in.
    var free = true;

    function doneCount() {
      var n = 0;
      Object.keys(done).forEach(function (k) {
        if (done[k]) n += 1;
      });
      return n;
    }

    function view() {
      return {
        planId: (plan && plan.planId) || "",
        title: (plan && plan.title) || "",
        rationale: (plan && plan.rationale) || "",
        free: free,
        activeIndex: activeIndex,
        complete: stages.length > 0 && doneCount() >= stages.length,
        activeStage:
          !free && activeIndex >= 0 && activeIndex < stages.length ? stages[activeIndex] : null,
        stages: stages.map(function (s, i) {
          return {
            exerciseId: s.exerciseId,
            stageKind: s.stageKind,
            title: s.title,
            durationS: s.durationS,
            // Free mode masks only the ACTIVE highlight (no rung is "where
            // you are" outside the plan) — done stays done, or the entry
            // pill's progress ("x/n done", "complete ✓") could never render
            // and finished work vanished the moment the user stepped out.
            status: stageStatus(i, free ? -1 : activeIndex, done),
          };
        }),
      };
    }

    // Mark the active stage done and move forward to the next not-yet-done
    // stage (already-done rungs are skipped; the scan never revisits earlier
    // undone rungs — a rail click reaches those). In free mode (or with no
    // plan) it is a no-op. With no undone rung ahead the active index stays
    // put, and view().complete flips true once EVERY rung is done.
    function advance() {
      if (free || activeIndex < 0 || activeIndex >= stages.length) return view();
      done[activeIndex] = true;
      var next = activeIndex + 1;
      while (next < stages.length && done[next]) next += 1;
      if (next < stages.length) activeIndex = next;
      return view();
    }

    // Jump to a specific stage (rail click); clears the free-practice escape.
    function select(index) {
      if (index < 0 || index >= stages.length) return view();
      free = false;
      activeIndex = index;
      return view();
    }

    function switchToFree() {
      free = true;
      return view();
    }

    // Enter (or re-enter) the guided session: picks up where it left off —
    // the current rung if it still needs a take, else the first undone rung.
    // With every rung done it just leaves free mode (view().complete tells
    // the surface the session is finished).
    function resume() {
      free = false;
      if (activeIndex >= 0 && done[activeIndex]) {
        var next = 0;
        while (next < stages.length && done[next]) next += 1;
        if (next < stages.length) activeIndex = next;
      }
      return view();
    }

    return {
      view: view,
      advance: advance,
      select: select,
      switchToFree: switchToFree,
      resume: resume,
    };
  }

  root.vaSessionPlan = {
    STAGE_STATUS: STAGE_STATUS,
    FEEDBACK_MODES: FEEDBACK_MODES,
    DEFAULT_FEEDBACK_MODE: DEFAULT_FEEDBACK_MODE,
    normalizePlan: normalizePlan,
    stageStatus: stageStatus,
    stageForcesBlind: stageForcesBlind,
    resolveFeedbackMode: resolveFeedbackMode,
    createSessionMachine: createSessionMachine,
  };
})(typeof window !== "undefined" ? window : globalThis);
