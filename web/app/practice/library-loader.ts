/*
 * The exercise library behind the Practice surface: the select's items, the guided plan and
 * the reloads a goal or anchor change asks for. A reload asked for while a take runs waits
 * for the take to end; one that rebuilds the plan also waits for the take's recap decision.
 */
import { application } from '../application/bootstrap';
import { el } from '../shared/dom-helpers';
import * as SP from '../session-plan-logic';
import { registry } from './registry';
import type { PracticeState, PracticeUI } from './types';
import { takeBusy } from './take-machine';

export interface LibraryLoaderHost {
  state: PracticeState;
  ui: PracticeUI;
  /** True when the list may use the analysis runtime. Never asks: Save asks (recap-decision.ts). */
  runtimeUsable(): Promise<boolean>;
  updateExerciseInfo(): void;
  applyActiveStage(): void;
  /** True while a take runs or its recap waits for Save or Discard (session-ladder.ts railLocked). */
  railLocked(): boolean;
}

export function createLibraryLoader(host: LibraryLoaderHost) {
  const { state, ui } = host;
  // Numbers each exercise-list request so a reload drops the reply of the one it replaced.
  let exercisesRequest = 0;
  // The newest request, which a replaced request's promise waits on.
  let exercisesLatest: Promise<void> = Promise.resolve();
  // The newest request is in flight and rebuilds the plan.
  let fullReloadInFlight = false;

  // A take in progress holds every reload. A recap waiting for its decision also holds a reload
  // that rebuilds the plan, so the stage the take ran on stays until Save or Discard; an
  // items-only reload runs under the recap (pitch-target.ts marks the recap's target changed).
  function held(keepPlan?: boolean) {
    return keepPlan ? takeBusy(state) : host.railLocked();
  }

  // `reload` refetches a list already loaded or in flight: the plan and cues
  // follow the goal profile, so a goal chosen in-page or in Settings needs the new list.
  // `keepPlan` refreshes the items only (a new pitch anchor) and keeps today's ladder;
  // while a reload that rebuilds the plan is in flight, it rebuilds the plan too,
  // since it replaces that reload. The promise resolves once the newest list is in place.
  // The deferred reload's promise, shared by every caller that asked while a take ran.
  let deferredReloaded: Promise<void> | null = null;
  let deferredReload: (() => void) | null = null;
  function loadExercises(reload?: boolean, keepPlan?: boolean): Promise<void> {
    // A success fills the select until a reload replaces it; a failure clears the in-flight
    // guard so the next visit retries — a single bad response must not lock
    // the surface into free-practice-only for the rest of the page's life.
    if (!reload && (state.exercisesLoaded || state.exercisesLoading)) return exercisesLatest;
    state.exercisesLoading = true;
    const request = ++exercisesRequest;
    if (fullReloadInFlight) keepPlan = false;
    fullReloadInFlight = !keepPlan;
    // With saved recordings on a device without the runtime, the list needs the runtime
    // download: until Save or the picker's button downloads it, the picker offers the download.
    let needsAnalyzer = false;
    exercisesLatest = application
      .getExercises(async function () {
        needsAnalyzer = !(await host.runtimeUsable());
        return !needsAnalyzer;
      })
      .then(function (data): Promise<void> | void {
        if (request !== exercisesRequest) return exercisesLatest;
        offerAnalyzer(false);
        fullReloadInFlight = false;
        state.exercisesLoading = false;
        state.libraryProfile = structuredClone(data.profile);
        state.exercisesLoaded = true;
        state.exercisesById = {};
        while (ui.exerciseSelect.options.length > 1) ui.exerciseSelect.remove(1);
        (data && data.items ? data.items : []).forEach(function (ex) {
          state.exercisesById[ex.id] = ex;
          ui.exerciseSelect.appendChild(el('option', { text: ex.title, attrs: { value: ex.id } }));
        });
        // A reload keeps the picked exercise when the new list has it, and shows its new cue.
        if (!state.exercisesById[state.exercise]) state.exercise = '';
        ui.exerciseSelect.value = state.exercise;
        // A take started while the list loaded: the take keeps its plan and the reload repeats after it.
        if (held(keepPlan)) {
          void reloadExercisesAfterTake(keepPlan);
          return;
        }
        host.updateExerciseInfo();
        if (keepPlan && state.sessionMachine) {
          registry.call('onLibraryLoaded', data, state);
          return;
        }
        // Build the guided ladder from the server plan (tolerant: a missing or
        // empty plan leaves the rail collapsed and free practice as-is). A plan
        // that was PRESENT but normalized away is a server regression — say so,
        // or a garbage payload is indistinguishable from the feature not existing.
        const plan = SP ? SP.normalizePlan(data && data.session_plan) : null;
        if (plan) {
          state.plan = plan;
          state.sessionMachine = SP.createSessionMachine(plan);
          host.applyActiveStage();
        } else if (data && data.session_plan) {
          console.warn('Practice session_plan payload was malformed; guided ladder hidden.');
        }
        registry.call('onLibraryLoaded', data, state);
      })
      .catch(function (err): Promise<void> | void {
        if (request !== exercisesRequest) return exercisesLatest;
        fullReloadInFlight = false;
        state.exercisesLoaded = false;
        state.exercisesLoading = false;
        // A list already shown stays, so only a page that never had one offers the download.
        if (needsAnalyzer) offerAnalyzer(state.libraryProfile === null);
        else console.warn('Practice exercise list failed; free practice only until it loads.', err);
      });
    return exercisesLatest;
  }

  function offerAnalyzer(shown: boolean) {
    ui.analyzerCaption.hidden = !shown;
    ui.analyzerBtn.hidden = !shown;
  }

  // A goal changed in Settings needs the new list, but swapping it under a take
  // in progress or its recap would move the active stage away from the exercise
  // being practiced, so the reload waits for resetTransport or the recap decision.
  function reloadExercisesAfterTake(keepPlan?: boolean): Promise<void> {
    if (held(keepPlan)) {
      // A pending full reload (a goal change) outranks an items-only one.
      state.exercisesKeepPlan =
        (state.exercisesStale ? state.exercisesKeepPlan : true) && !!keepPlan;
      state.exercisesStale = true;
      deferredReloaded ??= new Promise<void>((resolve) => {
        deferredReload = resolve;
      });
      return deferredReloaded;
    }
    return loadExercises(true, keepPlan);
  }

  // Runs the reload a take deferred, once nothing holds it: the transport is idle again and,
  // for a reload that rebuilds the plan, the recap is saved or discarded.
  function reloadDeferred() {
    if (!state.exercisesStale || held(state.exercisesKeepPlan)) return;
    state.exercisesStale = false;
    const settle = deferredReload;
    deferredReload = null;
    deferredReloaded = null;
    void loadExercises(true, state.exercisesKeepPlan).then(settle);
  }

  return { loadExercises, reloadExercisesAfterTake, reloadDeferred };
}
