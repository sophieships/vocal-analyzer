/*
 * The live snapshot reference on the resonance gauge, set under "Your mark" in Take settings: a
 * value from the current live estimator, frozen from the gauge (its rolling median and how much
 * the reading varied) or pinned from a saved take, with the vowel, chain step and pitch it was read
 * at. It is neutral: no verdict color, no goal band, no score. The live reading moves with pitch as well as resonance, so the reference
 * names its task and the panel asks for the same vowel at a similar pitch.
 *
 * Pin takes the newest saved take from the current estimator whose vowel and step match the task
 * now; another task's take can be pinned only as a labeled exploration. The reference lasts for
 * this page load and is never stored; eligibility reads canonical Hz, whatever unit the gauge shows.
 */
import { live_resonance_estimator } from '../application/catalog.json';
import { button } from '../components/button';
import { prefs as P } from '../prefs';
import { dateLabel } from '../recordings-format';
import {
  createVowelSnapshotEngine,
  type SnapshotCalibrationSummary,
  type SnapshotMatchReading,
} from '../resonance-snapshot-engine';
import { setControlLocked } from '../shared/control-lock';
import { el, setText } from '../shared/dom-helpers';
import { createMachine } from '../shared/machine';
import { currentChain } from './chain-position';
import {
  announcement,
  caption,
  mark,
  pinChoices,
  sameTask,
  taskOf,
  taskText,
  type Reference,
  type SavedTake,
  type Task,
} from './snapshot-reference';
import { registerPracticeModule } from './registry';
import type { Gauge, PracticeState } from './types';
import { takeKind, takeLive } from './take-machine';
import {
  formatCalibrationProgress,
  formatScaleReadout,
  formatVowelBaselineCaption,
  formatVowelShiftReadout,
  medianShift,
} from './vowel-snapshot-logic';

const SHIFT_WINDOW_LEN = 5;

type VowelState =
  | { kind: 'idle' }
  | { kind: 'calibrating'; frames: number }
  | {
      kind: 'locked';
      summary: SnapshotCalibrationSummary;
      task: Task;
      latest: SnapshotMatchReading | null;
      recent: readonly number[];
    }
  | { kind: 'error'; message: string };

type VowelEvent =
  | { type: 'start_calibration' }
  | { type: 'calibration_progress'; frames: number }
  | { type: 'lock'; summary: SnapshotCalibrationSummary; task: Task }
  | { type: 'fail'; message: string }
  | { type: 'match'; reading: SnapshotMatchReading }
  | { type: 'reset_take' }
  | { type: 'clear' };

const vowelMachine = createMachine<VowelState, VowelEvent>({
  initial: { kind: 'idle' },
  step(current, event) {
    switch (event.type) {
      case 'start_calibration':
        return { kind: 'calibrating', frames: 0 };
      case 'calibration_progress':
        return current.kind === 'calibrating'
          ? { kind: 'calibrating', frames: event.frames }
          : current;
      case 'lock':
        return {
          kind: 'locked',
          summary: event.summary,
          task: event.task,
          latest: null,
          recent: [],
        };
      case 'fail':
        return { kind: 'error', message: event.message };
      case 'match': {
        if (current.kind !== 'locked') return current;
        const recent =
          event.reading.shift_pct != null
            ? [...current.recent, event.reading.shift_pct].slice(-SHIFT_WINDOW_LEN)
            : [];
        return { ...current, latest: event.reading, recent };
      }
      case 'reset_take':
        if (current.kind === 'locked') return { ...current, latest: null, recent: [] };
        if (current.kind === 'calibrating') return { kind: 'idle' };
        return current;
      case 'clear':
        return { kind: 'idle' };
      default: {
        const unhandled: never = event;
        return unhandled;
      }
    }
  },
  scopes: () => [],
  enter: () => {},
});

let state: PracticeState;
let mainEl: HTMLElement | null = null;
let reference: Reference = { source: 'none' };
let records: readonly SavedTake[] = [];
let gauge: Gauge | null = null;
let cached: {
  records: readonly SavedTake[];
  key: string;
  choices: ReturnType<typeof pinChoices>;
} | null = null;

const vowelEngine = createVowelSnapshotEngine();

const control = (label: string, onPress: () => void) =>
  button({ label, kind: 'secondary', dense: true, onPress });
const takeBtn = control('Snapshot', () => setReference(live()));
const pinBtn = control('Pin matching take', () => setReference(pinned('saved')));
const exploreBtn = control('Pin another take (exploration)', () =>
  setReference(pinned('exploration'))
);
const clearBtn = control('Clear', () =>
  setReference(reference.source === 'none' ? null : { source: 'none' })
);
const calibrateBtn = control('Calibrate vowel', () => toggleVowelCalibration());
const clearVowelBtn = control('Clear vowel', () => clearVowelBaseline());
const liveReadoutText = el('p', { class: 'va-snapshot__live' });
const captionText = el('p', { class: 'va-snapshot__caption' });
const reasonText = el('p', { class: 'va-snapshot__reason' });
const announcer = el('p', { class: 'va-visually-hidden', attrs: { 'aria-live': 'polite' } });
/** The snapshot's controls, which Take settings shows under "Your mark"; the gauge keeps the mark. */
export const resonanceMarkPanel = el('div', {
  class: 'va-snapshot',
  children: [
    liveReadoutText,
    el('div', {
      class: 'va-snapshot__actions',
      children: [calibrateBtn, clearVowelBtn, takeBtn, pinBtn, exploreBtn, clearBtn],
    }),
    captionText,
    reasonText,
    announcer,
  ],
});

function task(): Task {
  const chain = currentChain(state);
  return { vowel: chain?.vowel ?? null, step: chain?.step ?? null };
}

function live(): Reference | null {
  const view = takeLive(state) ? state.live?.dispView : null;
  if (!view?.stable || view.value === null) return null;
  return {
    source: 'live',
    median: view.value,
    lo: view.lo,
    hi: view.hi,
    task: task(),
    pitchHz: state.live?.centerView.value ?? null,
  };
}

/** Pin's choices for the task now, recomputed only when the records or the task change (sync runs per frame). */
function choices() {
  const now = task(),
    key = taskText(now);
  if (cached?.records !== records || cached.key !== key)
    cached = { records, key, choices: pinChoices(records, live_resonance_estimator, now) };
  return cached.choices;
}

function pinned(source: 'saved' | 'exploration'): Reference | null {
  const { matched, other } = choices();
  const record = source === 'saved' ? matched : other;
  return (
    record && {
      source,
      median: record.median_dispersion_hz!,
      recordId: record.id,
      takenAt: record.timestamp ? dateLabel(record.timestamp) : null,
      task: taskOf(record),
      audio: !!record.session_id,
    }
  );
}

function toggleVowelCalibration() {
  if (!takeLive(state)) return;
  if (vowelEngine.isUnavailable()) {
    const message = 'Vowel snapshot is unavailable in this browser.';
    vowelMachine.dispatch({ type: 'fail', message });
    announcer.textContent = message;
    sync();
    return;
  }
  const current = vowelMachine.get();
  if (current.kind !== 'calibrating') {
    vowelEngine.startCalibration();
    vowelMachine.dispatch({ type: 'start_calibration' });
    announcer.textContent = 'Calibrating vowel baseline. Hold your vowel and glide gently.';
    sync();
    return;
  }
  try {
    const summary = vowelEngine.finishCalibration();
    const calibratedTask = task();
    vowelMachine.dispatch({ type: 'lock', summary, task: calibratedTask });
    announcer.textContent = formatVowelBaselineCaption(summary, calibratedTask, task());
  } catch (err) {
    vowelEngine.clear();
    const message =
      err instanceof Error && err.message === 'wasm_unavailable'
        ? 'Vowel snapshot is unavailable in this browser.'
        : 'Not enough voiced frames to calibrate — hold the vowel for about 1 second.';
    vowelMachine.dispatch({ type: 'fail', message });
    announcer.textContent = message;
  }
  sync();
}

function clearVowelBaseline() {
  vowelEngine.clear();
  vowelMachine.dispatch({ type: 'clear' });
  announcer.textContent = 'Vowel baseline cleared';
  sync();
}

function setReference(next: Reference | null) {
  if (!next || !gauge) return;
  reference = next;
  announcer.textContent = announcement(reference, gauge.format);
  sync();
}

function sync() {
  if (!gauge) return;
  const running = takeLive(state);
  const vowel = vowelMachine.get();
  const vowelActive = vowel.kind === 'calibrating' || vowel.kind === 'locked';
  const nowTask = task();
  const feedbackMode = mainEl?.getAttribute('data-fb');
  const hideLiveNumbers = running && (feedbackMode === 'blind' || feedbackMode === 'glance');
  const engineUnavailable = vowelEngine.isUnavailable();
  gauge.view.setReference(
    state.exercisesById[state.exercise]?.guardrail ? { variant: 'none' } : mark(reference)
  );
  setText(calibrateBtn, vowel.kind === 'calibrating' ? 'Lock vowel baseline' : 'Calibrate vowel');

  if (hideLiveNumbers) {
    setText(
      liveReadoutText,
      feedbackMode === 'blind'
        ? 'Live resonance hidden in Blind mode.'
        : 'Live resonance hidden in Glance mode.'
    );
  } else if (vowel.kind === 'calibrating') {
    setText(liveReadoutText, formatCalibrationProgress(vowel.frames));
  } else if (vowel.kind === 'locked') {
    setText(
      liveReadoutText,
      sameTask(vowel.task, nowTask)
        ? formatVowelShiftReadout(medianShift(vowel.recent), vowel.latest)
        : 'Task changed — recalibrate for this vowel.'
    );
  } else if (running) {
    setText(liveReadoutText, formatScaleReadout(state.live?.resonanceScale));
  } else {
    setText(liveReadoutText, '');
  }

  const markCaption = caption(reference, gauge.format, live_resonance_estimator);
  const baseline =
    vowel.kind === 'locked' ? formatVowelBaselineCaption(vowel.summary, vowel.task, nowTask) : '';
  setText(captionText, [markCaption, baseline].filter(Boolean).join(' '));

  const { matched, other, reason } = choices();
  // sync runs on every live repaint, so each property is written only when it changes.
  (
    [
      [calibrateBtn, !running || hideLiveNumbers || engineUnavailable],
      [clearVowelBtn, !vowelActive],
      [takeBtn, hideLiveNumbers || !live()],
      [pinBtn, !matched || vowelActive],
      [exploreBtn, !other || vowelActive],
      [clearBtn, reference.source === 'none'],
    ] as const
  ).forEach(([node, off]) => {
    setControlLocked(node, off);
  });
  setText(
    reasonText,
    engineUnavailable
      ? 'Vowel snapshot is unavailable in this browser.'
      : vowel.kind === 'error'
        ? vowel.message
        : vowelActive
          ? ''
          : reason
  );
}

registerPracticeModule({
  id: 'resonance-snapshot',
  feature: 'The live snapshot reference',
  build(slots, practiceState) {
    state = practiceState;
    mainEl = slots.main;
    P.subscribe(() => sync());
  },
  onGaugeBuilt(built, def) {
    if (def.key !== 'formant_dispersion') return;
    gauge = built;
    sync();
  },
  onRecordsLoaded(list) {
    records = list;
    sync();
  },
  // A pin of the task the take starts on names the take's reference; the take context freezes it.
  takeContext: () => ({
    snapshot_source_record_id:
      !state.takeDefinition?.guardrail &&
      reference.source === 'saved' &&
      sameTask(reference.task, task())
        ? reference.recordId
        : null,
  }),
  onTakeStart: () => {
    if (vowelMachine.get().kind === 'calibrating') vowelEngine.clear();
    vowelMachine.dispatch({ type: 'reset_take' });
    sync();
  },
  onPcm(samples, sampleRateHz) {
    const vowel = vowelMachine.get();
    if (vowel.kind !== 'calibrating' && vowel.kind !== 'locked') return;
    if (vowel.kind === 'locked' && !sameTask(vowel.task, task())) return;
    const update = vowelEngine.feedPcm(samples, sampleRateHz);
    if (!update) {
      if (vowelEngine.isUnavailable()) {
        vowelMachine.dispatch({
          type: 'fail',
          message: 'Vowel snapshot is unavailable in this browser.',
        });
        sync();
      }
      return;
    }
    if (update.mode === 'calibrating') {
      vowelMachine.dispatch({ type: 'calibration_progress', frames: update.calibration_frames });
    } else if (update.mode === 'tracking' && update.match) {
      vowelMachine.dispatch({ type: 'match', reading: update.match });
    } else if (update.mode === 'idle' && vowel.kind === 'locked') {
      vowelMachine.dispatch({
        type: 'fail',
        message: 'Microphone changed — recalibrate vowel baseline.',
      });
      sync();
    }
  },
  onRenderLive: () => sync(),
  onExerciseChange: () => sync(),
  onTransportSync: () => {
    // Stop empties the announcement until the take is rated or skipped (U1-03).
    if (takeKind(state) === 'stopping') announcer.textContent = '';
    sync();
  },
  onReset: () => sync(),
});
