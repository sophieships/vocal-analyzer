/*
 * The live snapshot reference's rules: which saved take Pin may use, and how a reference reads and
 * draws. Pure, so the DOM half (resonance-snapshot.ts) and its tests share them.
 */
import type { ReferenceMark } from '../components/personal-reference';

export interface SavedTake {
  id: string;
  median_dispersion_hz?: number | null;
  timestamp?: string | null;
  dispersion_estimator?: string | null;
  chain_vowel?: string | null;
  chain_step?: number | null;
  /** The saved analysis of the take's audio; null when the take was kept without it. */
  session_id?: string | null;
}
export interface Task {
  vowel: string | null;
  step: number | null;
}
/**
 * Whether a saved take's setup tag equals the one of the microphone Practice uses now; `unknown` when
 * either has none. The tag also changes with the browser, its site data and the app's address.
 */
export type Microphone = 'same' | 'other' | 'unknown';
export type Reference =
  | { source: 'none' }
  | {
      source: 'live';
      median: number;
      lo: number | null;
      hi: number | null;
      task: Task;
      pitchHz: number | null;
    }
  | {
      source: 'saved' | 'exploration';
      median: number;
      recordId: string;
      takenAt: string | null;
      task: Task;
      audio: boolean;
      /** True when the take was of another task than the current one when it was pinned. */
      otherTask: boolean;
      microphone: Microphone;
    };
export interface ValueFormat {
  numeral(value: number): string;
  unit(): string;
}

export const taskOf = (record: SavedTake): Task => ({
  vowel: record.chain_vowel ?? null,
  step: record.chain_step ?? null,
});
export const sameTask = (a: Task, b: Task) => a.vowel === b.vowel && a.step === b.step;
export const taskText = (task: Task) =>
  task.vowel ? task.vowel + ', step ' + task.step : 'no vowel chain';

/** Compares the setup tag saved with a take to the one of the microphone in use. */
export const compareMicrophones = (
  saved: string | null | undefined,
  current: string | null | undefined
): Microphone => (!saved || !current ? 'unknown' : saved === current ? 'same' : 'other');

/**
 * Pin's choices among the `records` from `estimator`. `matched` is the newest take of `task` from
 * the microphone in use. `other`, for exploration, is the newest take of another task, or without a
 * match the newest take of `task`, whose microphone differs or is not known.
 */
export function pinChoices(
  records: readonly SavedTake[],
  estimator: string,
  task: Task,
  microphoneOf: (record: SavedTake) => Microphone
) {
  const ms = (record: SavedTake) => {
    const at = Date.parse(record.timestamp ?? '');
    return Number.isNaN(at) ? -Infinity : at;
  };
  const read = records.filter((record) => Number.isFinite(record.median_dispersion_hz));
  const eligible = read
    .filter((record) => record.dispersion_estimator === estimator)
    .sort((a, b) => ms(b) - ms(a));
  const ofTask = eligible.filter((record) => sameTask(taskOf(record), task));
  const matched = ofTask.find((record) => microphoneOf(record) === 'same') ?? null;
  const other =
    (matched ? null : ofTask[0]) ??
    eligible.find((record) => !sameTask(taskOf(record), task)) ??
    null;
  const reason = matched
    ? ''
    : ofTask.length
      ? ofTask.some((record) => microphoneOf(record) === 'unknown')
        ? "Pin can't confirm that your matching take used this microphone."
        : 'Pin needs a matching take made with this microphone, browser and site data.'
      : eligible.length
        ? 'Pin needs a saved take of ' + taskText(task) + '.'
        : read.length
          ? 'Pin needs a saved take from the current live estimator.'
          : 'Pin needs a saved take with a live resonance reading.';
  return { matched, other, reason };
}

type ActiveReference = Exclude<Reference, { source: 'none' }>;

const MICROPHONE_NOTE: Record<'panel' | 'gauge' | 'spoken', Record<Microphone, string>> = {
  panel: {
    same: '',
    other: ', with a different microphone, browser or site data',
    unknown: ', microphone not known',
  },
  gauge: { same: '', other: ', different setup', unknown: ', setup not known' },
  spoken: {
    same: '',
    other: 'Your mark was made with a different microphone, browser or site data.',
    unknown: "The app can't confirm that your mark was made with this microphone.",
  },
};

/** The gauge label's note on the microphone, as a sentence for screen readers. It holds no number. */
export const spokenNote = (reference: Reference) =>
  'microphone' in reference ? MICROPHONE_NOTE.spoken[reference.microphone] : '';

function sourceText(reference: ActiveReference, surface: 'panel' | 'gauge') {
  const { vowel, step } = reference.task;
  const task = vowel
    ? `on “${vowel}”${step === null ? '' : ` step ${step}`}`
    : 'outside a vowel chain';
  if (reference.source === 'live') {
    const pitch =
      surface === 'panel' && reference.pitchHz !== null
        ? `, pitch near ${Math.round(reference.pitchHz)} Hz`
        : '';
    return `a live snapshot ${task}${pitch}`;
  }
  const audio = reference.audio ? '' : ' without audio';
  const date = surface === 'panel' && reference.takenAt ? `, recorded ${reference.takenAt}` : '';
  const other = reference.otherTask ? ', not your current task' : '';
  const setup = MICROPHONE_NOTE[surface][reference.microphone];
  // A phone's gauge has room for one of the two; the panel says both.
  const differs = surface === 'panel' ? other + setup : other || setup;
  return `a saved take${audio} ${task}${date}${differs}`;
}

function markSentence(reference: ActiveReference, format: ValueFormat) {
  const value = `${format.numeral(reference.median)} ${format.unit()}`;
  return `Your mark is ${value} from ${sourceText(reference, 'panel')}.`;
}

function spread(lo: number, hi: number, format: ValueFormat) {
  const ends = [format.numeral(lo), format.numeral(hi)].sort(
    (a, b) => parseFloat(a) - parseFloat(b)
  );
  return ends.join('–') + ' ' + format.unit();
}

export function caption(reference: Reference, format: ValueFormat, estimator: string): string {
  if (reference.source === 'none') return '';
  return `${markSentence(reference, format)} Measured with ${estimator}.`;
}

export function announcement(reference: Reference, format: ValueFormat): string {
  if (reference.source === 'none') return 'Your mark was cleared.';
  const varied =
    reference.source === 'live' && reference.lo !== null && reference.hi !== null
      ? ` The reading varied over ${spread(reference.lo, reference.hi, format)}.`
      : '';
  return markSentence(reference, format) + varied;
}

export function mark(reference: Reference): ReferenceMark {
  if (reference.source === 'none') return { variant: 'none' };
  return {
    variant: reference.source === 'live' ? 'live' : reference.audio ? 'saved' : 'unavailable',
    value: reference.median,
    spread:
      reference.source === 'live' && reference.lo !== null && reference.hi !== null
        ? { low: reference.lo, high: reference.hi }
        : null,
    source: sourceText(reference, 'gauge'),
  };
}
