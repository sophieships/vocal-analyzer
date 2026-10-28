/*
 * Feedback fading (guide/glance/blind): the saved mode, the mode a segment or a carryover stage
 * forces, and the segmented control that shows and sets it.
 */
import { segmented } from '../components/segmented';
import { patchSurfaceDisplays, prefs as P, type Preferences } from '../prefs';
import * as SP from '../session-plan-logic';
import type { SegmentMachine } from './take-context';
import type { PracticeState, PracticeUI } from './types';

export const FEEDBACK_CHOICES = [
  { value: "guide", label: "Guide" },
  { value: "glance", label: "Glance" },
  { value: "blind", label: "Blind" },
] as const;

// The saved surface feedback mode, defaulting to guide for a missing/unknown
// value (keeps today's always-on gauges).
export function savedFeedbackMode(prefs: Preferences | null) {
  var sd = prefs && prefs.surface_display && prefs.surface_display.practice;
  var mode = sd && sd.feedback_mode;
  return SP && mode && SP.FEEDBACK_MODES.indexOf(mode) !== -1 ? mode : "guide";
}

export interface FeedbackFadingHost {
  state: PracticeState;
  ui: PracticeUI;
  /** The take's segment machine, or null outside a sequenced take. */
  machine(): SegmentMachine | null;
  /** The mode the take ended in, held while Stop finishes. */
  endingFeedback(): SP.FeedbackMode | null;
  /** The stage kind that drives feedback forcing. */
  stageKind(): string | null;
  persistExposure(): void;
  setStatus(msg: string): void;
  /** Shows the effective mode elsewhere, such as the Running header's feedback chip. */
  showMode(mode: string, locked: boolean): void;
}

export function createFeedbackFading(host: FeedbackFadingHost) {
  const { state, ui } = host;
  // Drive the fade from the effective mode: sets data-fb on the practice main
  // (CSS dims/hides the gauge zone and reveals the blind card) and syncs the
  // segmented control. Stats keep accruing — only the visuals change.
  function forcedFeedback(): 'blind' | 'guide' | null {
    const feedback = (state.running || state.starting || state.finishing) && state.take && host.machine()?.current().feedback;
    return feedback === 'hidden' ? 'blind' : feedback === 'shown' ? 'guide' : null;
  }

  function applyFeedbackMode() {
    if (!ui.main || !SP) return;
    var effective = state.finishing && host.endingFeedback()
      || SP.resolveFeedbackMode(state.feedbackMode, host.stageKind(), forcedFeedback());
    ui.main.setAttribute("data-fb", effective);
    var forced = forcedFeedback() !== null || SP.stageForcesBlind(host.stageKind());
    FEEDBACK_CHOICES.forEach(function (choice) {
      var btn = ui.feedbackButtons[choice.value];
      if (!btn) return;
      // The selected pill mirrors the EFFECTIVE mode: a forced-blind stage
      // shows Blind selected (the truth the surface is enacting), not the
      // saved mode it will return to — a disabled Guide reading as pressed
      // told the user (and aria-pressed told their screen reader) the
      // opposite of what the gauges were doing.
      btn.setAttribute("aria-pressed", choice.value === effective ? "true" : "false");
      // A carryover stage locks the control to blind (ear-first by design).
      btn.disabled = forced;
      btn.title = forced ? "This stage is ear-first — reviewed in the recap." : "";
    });
    host.showMode(effective, forced);
  }

  // Persist the feedback mode as surface_display.practice.feedback_mode through
  // the shared prefs store (optimistic; the subscription reconciles/reverts).
  // Mirrors setGauges: applies locally first so a click before the prefs GET
  // resolves still lands and still PATCHes. The PATCH names ONLY feedback_mode —
  // the server merges per field, so this can never clobber a stored
  // gender_coding (the old whole-object body reset it to "inherit" whenever the
  // click raced the prefs GET).
  function setFeedbackMode(mode: string) {
    if ((mode !== "guide" && mode !== "glance" && mode !== "blind") || mode === state.feedbackMode) return;
    state.feedbackMode = mode;
    // A change during startup (the microphone prompt) applies to the take from its first frame.
    const machine = host.machine();
    if (machine && (state.starting || state.running)) {
      machine.setFeedback(SP.resolveFeedbackMode(mode, host.stageKind()), state.client?.captureClock.now() ?? 0);
      host.persistExposure();
    }
    applyFeedbackMode();
    patchSurfaceDisplays(P, { practice: { feedback_mode: mode } }).catch(function (err) {
      console.warn("Practice feedback mode failed to save", err);
      host.setStatus("Couldn't save the feedback mode.");
    });
  }

  function feedbackControl() {
    const control = segmented({ label: "Feedback", options: [...FEEDBACK_CHOICES], value: "guide", onChange: setFeedbackMode });
    ui.feedbackButtons = {};
    FEEDBACK_CHOICES.forEach(function (choice, i) { ui.feedbackButtons[choice.value] = control.children[i] as HTMLButtonElement; });
    return control;
  }

  return { forcedFeedback, applyFeedbackMode, feedbackControl, setFeedbackMode };
}
