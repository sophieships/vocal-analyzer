/*
 * Feedback fading (guide/glance/blind): the saved mode, the mode a segment or a carryover stage
 * forces, and Take settings' Feedback group that shows and sets it: the segmented control, the
 * line on the chosen mode and the locked chip a stage that forces Blind shows in its place.
 */
import { chip } from '../components/chip';
import { segmented } from '../components/segmented';
import { patchSurfaceDisplays, prefs as P, type Preferences } from '../prefs';
import * as SP from '../session-plan-logic';
import { el, setText } from '../shared/dom-helpers';
import type { SegmentMachine } from './take-context';
import type { PracticeState, PracticeUI } from './types';
import { takeBusy } from './take-machine';

export const FEEDBACK_CHOICES = [
  { value: 'guide', label: 'Guide' },
  { value: 'glance', label: 'Glance' },
  { value: 'blind', label: 'Blind' },
] as const;

// What each mode does, under the choice.
const FEEDBACK_NOTES: Record<string, string> = {
  guide:
    'Guide shows the number, your band and the trace while you speak. You can change this during a take.',
  glance: "Glance keeps the band's fill and hides the number. Press and hold to peek.",
  blind: 'Blind hides the gauge. You listen; the numbers wait for the recap.',
};

// The locked chip a stage that forces Blind shows in place of the feedback choice.
export function blindForStageChip() {
  const node = chip({ text: 'Blind for this stage', icon: 'lock' });
  node.setAttribute('role', 'note');
  return node;
}

// The saved surface feedback mode, defaulting to guide for a missing/unknown
// value (keeps today's always-on gauges).
export function savedFeedbackMode(prefs: Preferences | null) {
  const sd = prefs && prefs.surface_display && prefs.surface_display.practice;
  const mode = sd && sd.feedback_mode;
  return SP && mode && SP.FEEDBACK_MODES.indexOf(mode) !== -1 ? mode : 'guide';
}

export interface FeedbackFadingHost {
  state: PracticeState;
  ui: PracticeUI;
  /** The machine recording the take's exposure (run.takeExposure), or null outside a take. */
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
  // Take settings' segmented control, once feedbackControl built it.
  let modeChoice: HTMLElement | null = null;
  // Drive the fade from the effective mode: sets data-fb on the practice main
  // (CSS dims/hides the gauge zone and reveals the blind card) and syncs the
  // segmented control. Stats keep accruing — only the visuals change.
  // `ending`: the take is being finished into its recap, which keeps the segment's display.
  function forcedFeedback(ending = false): 'blind' | 'guide' | null {
    const feedback =
      (ending || takeBusy(state)) && state.take && host.machine()?.current().feedback;
    return feedback === 'hidden' ? 'blind' : feedback === 'shown' ? 'guide' : null;
  }

  const effectiveMode = () =>
    host.endingFeedback() ||
    SP.resolveFeedbackMode(state.feedbackMode, host.stageKind(), forcedFeedback());

  function applyFeedbackMode() {
    if (!ui.main || !SP) return;
    const effective = effectiveMode();
    ui.main.setAttribute('data-fb', effective);
    if (effective === 'blind' && ui.guardrail) ui.guardrail.hidden = true;
    const forced = forcedFeedback() !== null || SP.stageForcesBlind(host.stageKind());
    FEEDBACK_CHOICES.forEach(function (choice) {
      const btn = ui.feedbackButtons[choice.value];
      if (!btn) return;
      // The selected pill mirrors the EFFECTIVE mode: a forced-blind stage
      // shows Blind selected (the truth the surface is enacting), not the
      // saved mode it will return to — a disabled Guide reading as pressed
      // told the user (and aria-pressed told their screen reader) the
      // opposite of what the gauges were doing.
      btn.setAttribute('aria-pressed', choice.value === effective ? 'true' : 'false');
      // A carryover stage locks the control to blind (ear-first by design).
      btn.disabled = forced;
      btn.title = forced ? 'This stage is always Blind.' : '';
    });
    if (modeChoice) {
      const stageLocked = SP.stageForcesBlind(host.stageKind());
      modeChoice.hidden = stageLocked;
      ui.feedbackLock.hidden = !stageLocked;
      setText(ui.feedbackNote, FEEDBACK_NOTES[effective] ?? '');
    }
    host.showMode(effective, forced);
  }

  // Persist the feedback mode as surface_display.practice.feedback_mode through
  // the shared prefs store (optimistic; the subscription reconciles/reverts).
  // Mirrors setGauges: applies locally first so a click before the prefs GET
  // resolves still lands and still PATCHes. The PATCH names ONLY feedback_mode —
  // the server merges per field, so this can never clobber another stored field.
  function setFeedbackMode(mode: string) {
    if ((mode !== 'guide' && mode !== 'glance' && mode !== 'blind') || mode === state.feedbackMode)
      return;
    state.feedbackMode = mode;
    // A change during startup (the microphone prompt) applies to the take from its first frame.
    const machine = host.machine();
    if (machine && takeBusy(state)) {
      machine.setFeedback(
        SP.resolveFeedbackMode(mode, host.stageKind()),
        state.liveTake?.client.captureClock.now() ?? 0
      );
      host.persistExposure();
    }
    applyFeedbackMode();
    patchSurfaceDisplays(P, { practice: { feedback_mode: mode } }).catch(function (err) {
      console.warn('Practice feedback mode failed to save', err);
      host.setStatus("Couldn't save the feedback mode.");
    });
  }

  function feedbackControl() {
    const control = (modeChoice = segmented({
      label: 'Feedback',
      options: [...FEEDBACK_CHOICES],
      value: 'guide',
      onChange: setFeedbackMode,
    }));
    ui.feedbackButtons = {};
    FEEDBACK_CHOICES.forEach(function (choice, i) {
      ui.feedbackButtons[choice.value] = control.children[i] as HTMLButtonElement;
    });
    ui.feedbackLock = blindForStageChip();
    ui.feedbackLock.hidden = true;
    ui.feedbackNote = el('p', { class: 'va-caption' });
    return el('div', {
      class: 'va-take-settings__feedback',
      children: [control, ui.feedbackLock, ui.feedbackNote],
    });
  }

  return { forcedFeedback, effectiveMode, applyFeedbackMode, feedbackControl, setFeedbackMode };
}
