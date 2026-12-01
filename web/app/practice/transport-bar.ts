/*
 * The transport and the controls around it (PRACTICE.md decisions 7, 8, 12 and 13): the
 * transport's Start/Stop circle and Settings button, the Running header, the exercise picker
 * with the guided session's entry, the session header and the take's sequence controls.
 */
import { button } from '../components/button';
import { icon } from '../components/icons';
import { transport } from '../components/transport';
import { phoneLayout } from '../phone-layout';
import { clock } from '../recordings-format';
import { el, errorMessage } from '../shared/dom-helpers';
import { blindForStageChip, FEEDBACK_CHOICES } from './feedback-fading';
import { liveResonanceTierChip } from './gauge-defs';
import { choiceChip, runningHeader } from './practice-controls';
import { sessionHeader } from './session-header';
import {
  enterGuidedSession,
  FREE_PRACTICE_COPY,
  renderSessionPlan,
  updateExerciseInfo,
} from './session-ladder';
import { openSessionSheet } from './session-sheet';
import type { PracticeSurface } from './surface';
import { start } from './take-start';
import { confirmPracticeDownload, segmentAction, stop } from './transport';
import { syncTransportStatus } from './transport-status';
import { openTakeSettings } from './take-settings';
import { recapPending, takeBusy, takeLive } from './take-machine';

// The transport's Settings button: the gear and the word, named "Take settings"; on a phone the
// word sits under the gear's 44 px square (practice-transport.css).
function settingsButton(surface: PracticeSurface) {
  const node: HTMLButtonElement = el('button', {
    class: 'va-btn va-btn--secondary va-btn--dense',
    attrs: { type: 'button', 'aria-label': 'Take settings' },
    on: { click: () => openTakeSettings(surface, node) },
    children: [
      el('span', { class: 'va-transport__gear', children: [icon('settings', 20)] }),
      el('span', { text: 'Settings' }),
    ],
  });
  return node;
}

export function buildTransportControls(surface: PracticeSurface) {
  const { state, ui } = surface;
  // One circle starts and stops a take. When the server acknowledges quickly, the second click
  // of a double click on Start lands on Stop, so Stop ignores a click whose detail (the click
  // count) says it ended a double click.
  ui.transport = transport({
    clock: (seconds) => clock(seconds) ?? '0:00',
    settings: settingsButton(surface),
    onPress: function (e) {
      if (!takeLive(state)) start(surface);
      else if (e.detail < 2) stop(surface);
    },
  });
  ui.transportBtn = ui.transport.button;
  // The take's messages go to the transport's caption; the microphone's name and idle level to its right end.
  ui.status = ui.transport.caption;
  surface.microphone.watch({
    name: () => syncTransportStatus(surface),
    level: (value) => {
      if (!takeBusy(state) && !ui.main.dataset.micProblem) ui.transport.setLevel(value);
    },
  });
  phoneLayout?.addEventListener('change', () => syncTransportStatus(surface));
  syncTransportStatus(surface);
  // While a take runs the exercise is a label (it cannot change mid-take) and feedback is a chip.
  ui.feedbackChip = choiceChip({
    title: 'Feedback',
    options: FEEDBACK_CHOICES,
    value: 'guide',
    onChange: surface.fading.setFeedbackMode,
  });
  ui.runningHeader = runningHeader(ui.feedbackChip);
  ui.storageNotice = el('p', {
    class: 'va-practice__status',
    attrs: { role: 'status', hidden: '' },
  });
  ui.exerciseSelect = el('select', {
    class: 'va-exercise-picker__select',
    attrs: { 'aria-label': 'Exercise' },
    on: {
      change: function (e) {
        // The select is disabled from the Start click to the take's end, so a change during a take
        // can only be programmatic (an extension, autofill): refuse it and resync the control.
        if (takeBusy(state)) {
          (e.target as HTMLSelectElement).value = state.exercise;
          return;
        }
        state.exercise = (e.target as HTMLSelectElement).value;
        // A manual pick that diverges from the active rung drops the ladder to free practice, so a
        // saved take never records a stage that was not practiced. Mid-recap changes skip the
        // switch: the pending advance must still land on the practiced rung.
        if (state.sessionMachine && !recapPending(state)) {
          const v = state.sessionMachine.view();
          if (!v.free && (!v.activeStage || v.activeStage.exerciseId !== state.exercise)) {
            state.sessionMachine.switchToFree();
            renderSessionPlan(state, ui);
          }
        }
        updateExerciseInfo(surface);
        // A manually picked carryover exercise forces Blind, and leaving one restores the saved mode.
        surface.fading.applyFeedbackMode();
      },
    },
    children: [el('option', { text: 'Free practice', attrs: { value: '' } })],
  });
}

// The exercise picker: the exercise's title and caption with a chevron, the native select over
// them to take the choice, and under it the guided session's entry (free mode) or the stage's
// caption (guided). While a take runs it reads as a label from 640 px (practice-idle.css). In guided mode the session header sits above the picker; while a take runs on a
// phone the Running header carries a second one, so each screen width shows one.
export function buildSessionControls(surface: PracticeSurface) {
  const { ui } = surface;
  ui.exerciseTitle = el('h2', { class: 'va-exercise-picker__title', text: 'Free practice' });
  ui.exerciseTag = liveResonanceTierChip();
  ui.exerciseTag.hidden = true;
  ui.exerciseCopy = el('p', { class: 'va-exercise-picker__caption', text: FREE_PRACTICE_COPY });
  ui.sessionEntryBtn = button({
    label: '',
    kind: 'secondary',
    dense: true,
    onPress: function () {
      enterGuidedSession(surface);
    },
  });
  ui.sessionEntryBtn.hidden = true;
  ui.analyzerCaption = el('p', {
    class: 'va-caption',
    text: ANALYZER_FOR_EXERCISES,
    attrs: { hidden: '' },
  });
  ui.analyzerBtn = button({
    label: 'Download the analyzer',
    kind: 'secondary',
    dense: true,
    onPress: function () {
      void downloadForExercises(surface);
    },
  });
  ui.analyzerBtn.hidden = true;
  ui.stageCaption = el('p', { class: 'va-caption', attrs: { hidden: '' } });
  const open = function (opener: HTMLElement) {
    openSessionSheet(surface, opener);
  };
  ui.sessionHeader = sessionHeader(open);
  ui.runningSessionHeader = sessionHeader(open);
  ui.stageLock = blindForStageChip();
  ui.stageLock.hidden = true;
  // The catalog's session block: the header and, on a stage that forces Blind, its locked chip.
  ui.sessionBlock = el('div', {
    class: 'va-practice__session',
    attrs: { 'data-block': 'session_plan', hidden: '' },
    children: [ui.sessionHeader.root, ui.stageLock],
  });
  ui.exercisePicker = el('div', {
    class: 'va-exercise-picker',
    children: [
      el('div', {
        class: 'va-exercise-picker__main',
        children: [
          el('div', {
            class: 'va-exercise-picker__text',
            children: [
              el('div', {
                class: 'va-exercise-picker__head',
                children: [ui.exerciseTitle, ui.exerciseTag],
              }),
              ui.exerciseCopy,
            ],
          }),
          icon('chevron-down'),
          ui.exerciseSelect,
        ],
      }),
      ui.stageCaption,
      ui.sessionEntryBtn,
      ui.analyzerCaption,
      ui.analyzerBtn,
    ],
  });
}

const ANALYZER_FOR_EXERCISES =
  "Exercises and today's session come from your recordings and need the analyzer.";

// The button under the picker while the exercise list waits for the analyzer. It asks like Save;
// once the download ends the list loads and today's session entry takes the button's place and
// its focus. Not now leaves the button focused, and a failed size read says why in its caption.
async function downloadForExercises(surface: PracticeSurface) {
  const { ui } = surface;
  ui.analyzerCaption.textContent = ANALYZER_FOR_EXERCISES;
  let agreed: boolean;
  try {
    agreed = await confirmPracticeDownload(ui);
  } catch (error) {
    ui.analyzerCaption.textContent = "Couldn't check the analyzer: " + errorMessage(error);
    ui.analyzerBtn.focus();
    return;
  }
  if (!agreed) {
    ui.analyzerBtn.focus();
    return;
  }
  const focused = document.activeElement;
  await surface.library.reloadExercisesAfterTake();
  const unmoved = document.activeElement === focused || document.activeElement === document.body;
  if (ui.analyzerBtn.hidden && !ui.sessionEntryBtn.hidden && unmoved) ui.sessionEntryBtn.focus();
}

// Previous, Next and Finish step a sequenced take; they sit under the gauge.
export function buildSequenceControls(surface: PracticeSurface) {
  const segments = el('div', {
    class: 'va-practice__sequence',
    attrs: { 'aria-label': 'Sequence controls' },
  });
  for (const [action, label] of [
    ['previous', 'Previous'],
    ['next', 'Next'],
    ['finish', 'Finish'],
  ] as const) {
    segments.appendChild(
      el('button', {
        class: 'btn-ghost',
        text: label,
        attrs: { type: 'button' },
        on: { click: () => segmentAction(surface, action) },
      })
    );
  }
  segments.hidden = true;
  surface.slots.transportRow.appendChild(segments);
  surface.run.sequenceControls = segments;
}
