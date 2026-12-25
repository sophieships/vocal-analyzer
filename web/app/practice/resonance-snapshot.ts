/*
 * The live snapshot reference on the resonance gauge, set under "Your mark" in Take settings: a
 * value from the current live estimator, frozen from the gauge (its rolling median and how much
 * the reading varied) or pinned from a saved take, with the vowel, chain step and pitch it was read
 * at. It is neutral: no verdict color, no goal band, no score. The live reading moves with pitch as well as resonance, so the reference
 * names its task and the panel asks for the same vowel at a similar pitch.
 *
 * Pin takes the newest saved take from the current estimator whose vowel, step and microphone match
 * the ones now; a take of another task, or from another or unknown microphone, can be pinned only as
 * a labeled exploration. A take's microphone is the setup tag in its saved analysis. The reference
 * lasts for this page load and is never stored; eligibility reads canonical Hz, whatever unit the
 * gauge shows.
 */
import { live_resonance_estimator } from '../application/catalog.json';
import { button } from '../components/button';
import { prefs as P } from '../prefs';
import { dateLabel } from '../recordings-format';
import { listSavedSessions } from '../studio/library-data';
import { parseRoute } from '../studio/routes';
import { uploadQueue } from '../upload-queue';
import { application, openVowelSnapshot } from '../application/bootstrap';
import type {
  SnapshotCalibrationSummary,
  SnapshotMatchReading,
  SnapshotReply,
} from '../application/vowel-snapshot';
import { createVowelSnapshotEngine } from '../resonance-snapshot-engine';
import { setControlLocked } from '../shared/control-lock';
import { el, setText } from '../shared/dom-helpers';
import { createMachine } from '../shared/machine';
import { currentChain } from './chain-position';
import {
  announcement,
  caption,
  compareMicrophones,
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
  recentShifts,
} from './vowel-snapshot-logic';

const vowelError = {
  unavailable: 'Vowel snapshot is unavailable in this browser.',
  restarted: 'The analyzer restarted. Calibrate your vowel again.',
  insufficient: 'Not enough voiced frames to calibrate — hold the vowel for about 1 second.',
  rate_changed: 'Microphone changed — recalibrate vowel baseline.',
};

let vowelEngine: ReturnType<typeof createVowelSnapshotEngine>;

type VowelState =
  | { kind: 'idle' }
  | { kind: 'calibrating' | 'locking'; id: string; frames: number; task: Task }
  | {
      kind: 'locked';
      id: string;
      summary: SnapshotCalibrationSummary;
      task: Task;
      latest: SnapshotMatchReading | null;
      recent: readonly number[];
    }
  | { kind: 'error'; message: string };

type VowelEvent =
  | SnapshotReply
  | { type: 'start_calibration'; id: string; task: Task }
  | { type: 'lock' }
  | { type: 'reset_take' }
  | { type: 'clear' };

const vowelMachine = createMachine<VowelState, VowelEvent>({
  initial: { kind: 'idle' },
  step(current, event) {
    switch (event.type) {
      case 'start_calibration':
        return { kind: 'calibrating', frames: 0, id: event.id, task: event.task };
      case 'progress':
        return current.kind === 'calibrating' ? { ...current, frames: event.frames } : current;
      case 'lock':
        return current.kind === 'calibrating' ? { ...current, kind: 'locking' } : current;
      case 'locked':
        if (current.kind !== 'locking') return current;
        return {
          kind: 'locked',
          id: current.id,
          summary: event.summary,
          task: current.task,
          latest: null,
          recent: [],
        };
      case 'error':
        return { kind: 'error', message: vowelError[event.reason] };
      case 'match': {
        if (current.kind !== 'locked' || !event.reading) return current;
        const recent = recentShifts(current.recent, event.reading);
        return { ...current, latest: event.reading, recent };
      }
      case 'gap':
      case 'reset_take':
        if (current.kind === 'locked')
          return current.latest ? { ...current, latest: null, recent: [] } : current;
        if (event.type === 'reset_take' && 'id' in current) return { kind: 'idle' };
        return current;
      case 'clear':
        return { kind: 'idle' };
      default: {
        const unhandled: never = event;
        return unhandled;
      }
    }
  },
  scopes: (s) => ('id' in s ? [s.id] : []),
  enter(s, _scope, { signal, dispatch }) {
    if (!('id' in s)) return;
    vowelEngine = createVowelSnapshotEngine(openVowelSnapshot, signal, (reply) => {
      if (reply.type !== 'error' && takeKind(state) !== 'running') return;
      if ('take' in reply && (reply.take !== state.take?.record_id || !sameTask(s.task, task())))
        return;
      dispatch(reply);
      if (reply.type === 'locked')
        announcer.textContent = formatVowelBaselineCaption(reply.summary, s.task, task());
      if (reply.type === 'error') announcer.textContent = vowelError[reply.reason];
      if (reply.type === 'locked' || reply.type === 'error') sync();
    });
  },
});
vowelMachine.subscribe((s) => {
  if (!('id' in s)) vowelEngine = undefined;
});

let state: PracticeState;
let mainEl: HTMLElement | null = null;
let reference: Reference = { source: 'none' };
let records: readonly SavedTake[] = [];
let gauge: Gauge | null = null;
/** The setup tag of the microphone Practice listens to; null while it is not known. */
let microphone: string | null = null;
/** The setup tag of each analysis read so far, null for one saved without a tag. */
const setups = new Map<string, string | null>();
let cached: {
  records: readonly SavedTake[];
  key: string;
  choices: ReturnType<typeof pinChoices>;
} | null = null;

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

const microphoneOf = (record: SavedTake | undefined) =>
  compareMicrophones(record?.session_id && setups.get(record.session_id), microphone);

/** Pin's choices for the task now, recomputed only when the records, the task or a microphone change (sync runs per frame). */
function choices() {
  const now = task(),
    key = taskText(now);
  if (cached?.records !== records || cached.key !== key)
    cached = {
      records,
      key,
      choices: pinChoices(records, live_resonance_estimator, now, microphoneOf),
    };
  return cached.choices;
}

/** Compares the pinned take and Pin's choices again, after the records or either microphone's tag changed. */
function compareAgain() {
  cached = null;
  if ('recordId' in reference) {
    const { recordId } = reference;
    const record = records.find(({ id }) => id === recordId);
    reference = {
      ...reference,
      audio: !!record?.session_id,
      microphone: microphoneOf(record),
    };
  }
  sync();
}

/** The analyses of the takes Pin could use whose setup tag was not read. */
const untagged = () =>
  records.flatMap(({ session_id, dispersion_estimator }) =>
    session_id && dispersion_estimator === live_resonance_estimator && !setups.has(session_id)
      ? [session_id]
      : []
  );

/** The untagged analyses that still run and that the page does not follow itself. */
async function running(): Promise<string[]> {
  try {
    const { items } = await application.listActiveJobs();
    const wanted = untagged();
    return items
      .map(({ id }) => id)
      .filter((id) => {
        const followed = uploadQueue.jobs.get(id);
        return wanted.includes(id) && (!followed || followed.status === 'error');
      });
  } catch (error) {
    console.warn('Running analyses did not load, so Pin reads their microphones later.', error);
    return [];
  }
}

// A take that the recovery notice, another tab or another device saved can still be in analysis.
// Practice asks at this interval whether it ended. It opens no event stream for it: a browser has
// about six connections to one server, and streams could take them all.
const ANALYSIS_CHECK_MS = 3000;
let check: ReturnType<typeof setTimeout> | undefined;
function checkLater(before: string[]) {
  if (!before.length) return;
  clearTimeout(check);
  check = setTimeout(() => {
    // The return to Practice loads the saved takes, and with them the tags, again.
    if (parseRoute().route !== 'practice') return;
    void running().then((now) => {
      if (before.every((id) => now.includes(id))) checkLater(now);
      else void readSetups();
    });
  }, ANALYSIS_CHECK_MS);
}

/** Reads the saved analyses' setup tags when a take Pin could use has one that was not read. */
async function readSetups() {
  if (!gauge || !untagged().length) return;
  // Running analyses come first: one that ends between the two reads is then in the second.
  const unfinished = await running();
  try {
    const { items } = await listSavedSessions();
    // An analysis that could not be read is listed without its audio details, and is read again later.
    for (const { id, audio_info } of items)
      if (audio_info) setups.set(id, audio_info.setup_fingerprint ?? null);
  } catch (error) {
    console.warn(
      "The saved takes' microphones did not load, so Pin treats them as unknown.",
      error
    );
  }
  compareAgain();
  checkLater(unfinished);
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
      otherTask: !sameTask(taskOf(record), task()),
      microphone: microphoneOf(record),
    }
  );
}

function toggleVowelCalibration() {
  if (takeKind(state) !== 'running') return;
  const current = vowelMachine.get();
  if (current.kind === 'locking') return;
  if (current.kind === 'calibrating') {
    vowelMachine.dispatch({ type: 'lock' });
    vowelEngine?.finishCalibration();
  } else {
    announcer.textContent = 'Calibrating vowel baseline. Hold your vowel and glide gently.';
    vowelMachine.dispatch({ type: 'start_calibration', id: crypto.randomUUID(), task: task() });
  }
  sync();
}

function clearVowelBaseline() {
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
  const vowelActive = 'id' in vowel;
  const nowTask = task();
  const feedbackMode = mainEl?.getAttribute('data-fb');
  const hideLiveNumbers = running && (feedbackMode === 'blind' || feedbackMode === 'glance');
  gauge.view.setReference(
    state.exercisesById[state.exercise]?.guardrail ? { variant: 'none' } : mark(reference)
  );
  const collecting = vowel.kind === 'calibrating' || vowel.kind === 'locking';
  setText(calibrateBtn, collecting ? 'Lock vowel baseline' : 'Calibrate vowel');

  if (hideLiveNumbers) {
    setText(
      liveReadoutText,
      feedbackMode === 'blind'
        ? 'Live resonance hidden in Blind mode.'
        : 'Live resonance hidden in Glance mode.'
    );
  } else if (collecting) {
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
      [calibrateBtn, takeKind(state) !== 'running' || hideLiveNumbers || vowel.kind === 'locking'],
      [clearVowelBtn, !vowelActive],
      [takeBtn, hideLiveNumbers || !live()],
      [pinBtn, !matched || vowelActive],
      [exploreBtn, !other || vowelActive],
      [clearBtn, reference.source === 'none'],
    ] as const
  ).forEach(([node, off]) => {
    setControlLocked(node, off);
  });
  setText(reasonText, vowel.kind === 'error' ? vowel.message : vowelActive ? '' : reason);
}

registerPracticeModule({
  id: 'resonance-snapshot',
  feature: 'The live snapshot reference',
  build(slots, practiceState) {
    state = practiceState;
    mainEl = slots.main;
    P.subscribe(() => sync());
    // A take's analysis, and the tag in it, can finish after its record loaded.
    uploadQueue.subscribe((event) => {
      if (event.type === 'done' && records.some((record) => record.session_id === event.id))
        void readSetups();
    });
  },
  onGaugeBuilt(built, def) {
    if (def.key !== 'formant_dispersion') return;
    gauge = built;
    sync();
    void readSetups();
  },
  onRecordsLoaded(list) {
    records = list;
    compareAgain();
    void readSetups();
  },
  onMicrophone(tag) {
    microphone = tag;
    compareAgain();
  },
  // A pin of the task the take starts on names the take's reference, and the take context freezes it.
  // It stays only if the input the take opened also made the pinned take.
  takeContext(_state, frozen) {
    const pin =
      !state.takeDefinition?.guardrail &&
      reference.source === 'saved' &&
      sameTask(reference.task, task())
        ? reference.recordId
        : null;
    if (!frozen) return { snapshot_source_record_id: pin };
    const chosen = frozen.snapshot_source_record_id;
    const same = microphoneOf(records.find((record) => record.id === chosen)) === 'same';
    return { snapshot_source_record_id: same ? chosen : null };
  },
  onPcm(samples, sampleRateHz) {
    const vowel = vowelMachine.get();
    if (takeKind(state) !== 'running') return;
    if (!state.take || (vowel.kind !== 'calibrating' && vowel.kind !== 'locked')) return;
    if (sameTask(vowel.task, task()))
      vowelEngine?.feedPcm(samples, sampleRateHz, state.take.record_id);
    else vowelEngine?.skipPcm();
  },
  onRenderLive: () => sync(),
  onExerciseChange: () => sync(),
  onTransportSync: () => {
    // Stop empties the announcement until the take is rated or skipped (U1-03).
    if (takeKind(state) === 'stopping') announcer.textContent = '';
    if (takeKind(state) !== 'running') vowelMachine.dispatch({ type: 'reset_take' });
    sync();
  },
  onReset: () => sync(),
});
