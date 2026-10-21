export interface Stage { exerciseId: string; stageKind: string; title: string; durationS: number | null }
export interface Plan { planId: string; title: string; rationale: string; stages: Stage[] }
export type FeedbackMode = 'guide' | 'glance' | 'blind';
export type StageStatus = 'done' | 'active' | 'upcoming';
export var STAGE_STATUS: Record<string, StageStatus> = { DONE: "done", ACTIVE: "active", UPCOMING: "upcoming" };
export var FEEDBACK_MODES: string[] = ["guide", "glance", "blind"];
export var DEFAULT_FEEDBACK_MODE = "guide";
export function normalizePlan(payload: unknown): Plan | null {
  if (!payload || typeof payload !== "object") return null;
  var p = payload as Record<string, unknown>;
  var rawStages: unknown[] = Array.isArray(p.stages) ? p.stages : [];
  var stages: Stage[] = [];
  rawStages.forEach(function (value) {
    if (!value || typeof value !== "object") return;
    const s = value as Record<string, unknown>;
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
    planId: typeof p.plan_id === "string" ? p.plan_id : "",
    title: typeof p.title === "string" ? p.title : "",
    rationale: typeof p.rationale === "string" ? p.rationale : "",
    stages: stages,
  };
}
export function stageStatus(index: number, activeIndex: number, doneSet: Record<string, boolean>) {
  if (doneSet && doneSet[index]) return STAGE_STATUS.DONE;
  if (index === activeIndex) return STAGE_STATUS.ACTIVE;
  return STAGE_STATUS.UPCOMING;
}
export function stageForcesBlind(stageKind?: string | null) {
  return stageKind === "carryover";
}
export function resolveFeedbackMode(savedMode?: string | null, stageKind?: string | null,
    forced?: 'blind' | 'guide' | null): FeedbackMode {
  if (forced) return forced;
  if (stageForcesBlind(stageKind)) return "blind";
  return savedMode === "guide" || savedMode === "glance" || savedMode === "blind" ? savedMode : "guide";
}
export function createSessionMachine(plan: Plan | null) {
  var stages = (plan && plan.stages) || [];
  var activeIndex = stages.length ? 0 : -1;
  var done: Record<string, boolean> = {}; // index -> true once its take is saved/discarded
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
          status: stageStatus(i, free ? -1 : activeIndex, done),
        };
      }),
    };
  }
  function advance() {
    if (free || activeIndex < 0 || activeIndex >= stages.length) return view();
    done[activeIndex] = true;
    var next = activeIndex + 1;
    while (next < stages.length && done[next]) next += 1;
    if (next < stages.length) activeIndex = next;
    return view();
  }
  function select(index: number) {
    if (index < 0 || index >= stages.length) return view();
    free = false;
    activeIndex = index;
    return view();
  }

  function switchToFree() {
    free = true;
    return view();
  }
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
