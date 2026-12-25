/**
 * Two hundred simulated learners whose year is known. Each one's voice is a level that moves only
 * as its history says; everything else is day-to-day spread and measurement noise. The records are
 * built with the app's own exercise library, take context and take summary, so an anchor, a target
 * or a definition digest changes here exactly when it changes in the app.
 */
import type { Contracts } from '../../../web/app/application/contracts';
import type { SessionSummary } from '../../../web/app/application/generated';
import { resolveTargets } from '../../../web/app/application/targets';
import { exerciseBand, percentile, summarize } from '../../../web/app/practice-logic';
import { createTakeContext } from '../../../web/app/practice/take-context';
import type { PracticeRecord } from '../../../web/app/progress/trend-math';
import { resonanceScaleMdc95Pct } from '../../../web/app/studio/compare-logic';
import type { VocalCore } from '../../../web/vocal-core/vocal-core';

export const DAY_MS = 86400000;
export const DAYS = 364;
export const YEAR_START = Date.UTC(2026, 0, 1);
export const GOAL = 'feminine_reference';

export const HISTORIES = [
  'no change',
  'steady gain',
  'gain that fades',
  'plateau',
  'month off',
  'illness',
  'new microphone',
  'changed anchor',
  'different exercise each week',
  'practice only on good days',
] as const;
export type History = (typeof HISTORIES)[number];

/** Spreads the simulation assumes. README.md gives the source of each, or says that it has none. */
export interface Spread {
  /** One person's pitch from day to day, in semitones. */
  dayPitchSt: number;
  /** One person's whole-recording dispersion from day to day, in Hz. */
  dayDispersionHz: number;
  /** One person's resonance scale from day to day, in percent. */
  dayScalePct: number;
  /** Room noise from day to day, in dB. */
  noiseFloorDb: number;
  /** Speaking level from take to take, in dB. */
  voiceLevelDb: number;
}
export const SPREAD: Spread = {
  dayPitchSt: 0.6,
  dayDispersionHz: 15,
  dayScalePct: 1,
  noiseFloorDb: 3,
  voiceLevelDb: 3,
};

export type Speech = 'reading' | 'speech' | 'exercise';
export interface Learner {
  id: number;
  history: History;
  /** Rates Blind takes by how they went; the others rate at random. */
  hearsPitch: boolean;
  /** Newest first, as the app lists them. */
  sessions: SessionSummary[];
  practice: PracticeRecord[];
  /** What kind of speech each recording holds, by session id. */
  speech: Map<string, Speech>;
  /** The known change in the learner's usual pitch on a day, in semitones from day 0. */
  truePitchSt(day: number): number;
}

/** A small seeded generator (mulberry32), so a run repeats exactly. */
export function random(seed: number) {
  let a = seed >>> 0;
  const uniform = () => {
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
  const normal = (sd: number) =>
    sd * Math.sqrt(-2 * Math.log(1 - uniform())) * Math.cos(2 * Math.PI * uniform());
  return {
    uniform,
    normal,
    between: (lo: number, hi: number) => lo + (hi - lo) * uniform(),
  };
}

/** Semitones the usual voice has moved by `day`, for a learner whose full gain is `gain`. */
export function trueChange(history: History, gain: number, day: number): number {
  switch (history) {
    case 'steady gain':
      return (gain * day) / DAYS;
    case 'gain that fades':
      return day < 150 ? (gain * day) / 150 : Math.max(0, gain * (1 - (day - 150) / 150));
    case 'plateau':
      return Math.min(gain, (gain * day) / 120);
    case 'month off':
      // Half the gain, a month without practice that costs a semitone, then the other half.
      if (day < 180) return (gain / 2) * (day / 180);
      if (day < 210) return gain / 2 - (day - 180) / 30;
      return gain / 2 - 1 + (gain / 2 + 1) * ((day - 210) / (DAYS - 210));
    case 'illness':
      return day >= 200 && day < 214 ? -2 : 0;
    default:
      return 0;
  }
}

const ROTATION = [
  'constant-pitch',
  'pitch-glide',
  'pitch-stair',
  'chant',
  'intonation-arc',
  'phrase-read',
];
const FREE_SPEECH = new Set(['carryover-prompt', 'phrase-read']);
type Exercise = Contracts['ExerciseLibrary']['items'][number];

const shift = (hz: number, st: number) => hz * 2 ** (st / 12);

function targetAt(points: Exercise['targets'], at: number) {
  const next = points.findIndex((p) => p.time_s >= at);
  if (next <= 0) return points[next === 0 ? 0 : points.length - 1].value;
  const [a, b] = [points[next - 1], points[next]];
  if (b.time_s === a.time_s) return b.value;
  return a.value + ((b.value - a.value) * (at - a.time_s)) / (b.time_s - a.time_s);
}

export async function simulateLearner(
  core: VocalCore,
  id: number,
  seed: number,
  spread: Spread = SPREAD
): Promise<Learner> {
  const history = HISTORIES[id % HISTORIES.length];
  const rng = random(seed * 1000 + id);
  const base = {
    pitch: rng.between(135, 160),
    dispersion: rng.between(1040, 1150),
    scale: rng.between(0.95, 1.05),
    spreadSt: rng.between(2.5, 3.5),
  };
  const gain = rng.between(3, 5);
  const reads = rng.uniform() < 0.7;
  const blindFirst = rng.uniform() < 0.5;
  const hearsPitch = rng.uniform() < 0.5;
  const truePitchSt = (day: number) => trueChange(history, gain, day);
  const targets = resolveTargets({ goal_profile: GOAL }, { target_overrides: {} }, core);
  const band = targets.targets.pitch!;
  const sessions: SessionSummary[] = [];
  const practice: PracticeRecord[] = [];
  const pitches: { median: number; min: number; max: number }[] = [];
  const speech = new Map<string, Speech>();
  let savedAnchor: number | undefined;

  for (let day = 0; day < DAYS; day++) {
    const reading = reads && day % 7 === 6;
    const practiceDay = [0, 2, 4].includes(day % 7) && rng.uniform() < 0.85;
    const today = rng.normal(1);
    const roomDb = -60 + rng.normal(spread.noiseFloorDb);
    const todayDispersion = rng.normal(spread.dayDispersionHz);
    const todayScale = rng.normal(spread.dayScalePct);
    if (!reading && !practiceDay) continue;
    if (history === 'month off' && day >= 180 && day < 210) continue;
    // For three months every planned day is kept; then only days in the upper third are.
    if (history === 'practice only on good days' && day >= 90 && today < 0.43) continue;

    const level = truePitchSt(day);
    const usual = shift(base.pitch, level + today * spread.dayPitchSt);
    const newMic = history === 'new microphone' && day >= 180;
    let minute = 0;
    const save = (frames: number[], voicedS: number, kind: Speech, recordId: string | null) => {
      const at = new Date(YEAR_START + day * DAY_MS + (18 * 60 + minute++) * 60000).toISOString();
      const sid = `${id}-${sessions.length}`;
      const st = frames.map((hz) => 12 * Math.log2(hz));
      const mean = st.reduce((sum, v) => sum + v, 0) / st.length;
      const sem = kind === 'reading' ? 34 : 60;
      const median = summarize(frames, [], null, null).medianPitch!;
      const scaleSem = resonanceScaleMdc95Pct(voicedS) / (1.96 * Math.SQRT2);
      const noise = roomDb;
      const headlines: SessionSummary['headlines'] = {
        f0: median,
        formant_dispersion:
          base.dispersion + 15 * level + todayDispersion + rng.normal(sem) + (newMic ? 40 : 0),
        pitch_expressiveness: Math.sqrt(st.reduce((s, v) => s + (v - mean) ** 2, 0) / st.length),
      };
      // The app withholds the scale on a single vowel and under 3 s voiced.
      if (kind !== 'exercise')
        headlines.resonance_scale =
          base.scale *
          (1 + 0.012 * level) *
          Math.exp((todayScale + rng.normal(scaleSem)) / 100) *
          (newMic ? 1.03 : 1);
      sessions.push({
        id: sid,
        record_id: recordId,
        timestamp: at,
        headlines,
        audio_info: {
          sample_rate: 48000,
          setup_fingerprint: (newMic ? 'b' : 'a').repeat(32),
          effective_bandwidth_hz: 16000,
          noise_floor_dbfs: noise,
          estimated_snr_db: -25 + rng.normal(spread.voiceLevelDb) - noise,
        },
        pitch_confidence: rng.uniform() < (level < -1 ? 0.3 : 0.02) ? 'low' : 'high',
        pitch_iqr_hz: percentile(frames, 0.75)! - percentile(frames, 0.25)!,
        resonance_scale_voiced_s: kind === 'exercise' ? undefined : voicedS,
      });
      speech.set(sid, kind);
      pitches.unshift({
        median,
        min: Math.min(...frames),
        max: Math.max(...frames),
      });
      return at;
    };
    const talk = (seconds: number, takeSd: number) => {
      const center = shift(usual, rng.normal(takeSd));
      return Array.from({ length: seconds * 10 }, () => shift(center, rng.normal(base.spreadSt)));
    };

    if (reading) save(talk(22, 0.32), 22, 'reading', null);
    if (!practiceDay) continue;

    // Practice loads the library when it opens: targets follow the newest 100 recordings.
    const request = {
      key: GOAL,
      pitches: pitches.slice(0, 100),
      saved_pitch_anchor_hz: savedAnchor,
    };
    const library = JSON.parse(
      core.exerciseLibraryJson(JSON.stringify(request))
    ) as Contracts['ExerciseLibrary'];
    const take = async (exerciseId: string | null, mode: 'guide' | 'blind') => {
      const exercise = library.items.find((item) => item.id === exerciseId) ?? null;
      const free = !exercise || FREE_SPEECH.has(exercise.id);
      const duration = exercise?.duration_s ?? 10;
      const aim = mode === 'guide' ? 0.4 : 0.9;
      const bias = rng.normal(aim);
      const target = (i: number, n: number) => targetAt(exercise!.targets, (duration * i) / n);
      const frames = free
        ? talk(Math.round(duration * 0.7), 0.8)
        : Array.from({ length: Math.round(duration * 9) }, (_, i, n = Math.round(duration * 9)) =>
            shift(target(i, n), bias + rng.normal(0.4))
          );
      // An exercise is scored in its own range, free practice in the learner's band.
      const scored = exercise ? exerciseBand(exercise) : band;
      const summary = summarize(frames, [], scored?.low ?? null, scored?.high ?? null);
      const adherence =
        exercise &&
        (100 *
          frames.filter(
            (hz, i) =>
              Math.abs(1200 * Math.log2(hz / target(i, frames.length))) <= exercise.tolerance
          ).length) /
          frames.length;
      const recordId = `take-${id}-${practice.length}`;
      const at = save(frames, duration * 0.7, free ? 'speech' : 'exercise', recordId);
      const context = await createTakeContext(
        exercise,
        library.profile,
        targets,
        GOAL,
        mode,
        null,
        exercise?.sequences?.[0]?.id ?? null
      );
      context.record_id = recordId;
      context.started_at = at;
      const score = (adherence ?? summary.percentInTarget!) / 100;
      const heard = hearsPitch ? 1 + 4 * score + rng.normal(0.6) : rng.between(0.5, 5.5);
      practice.push({
        id: recordId,
        timestamp: at,
        context,
        exercise: exercise?.title ?? null,
        exercise_id: exercise?.id ?? null,
        exercise_adherence: adherence,
        percent_in_target: summary.percentInTarget,
        target_low: scored?.low ?? null,
        target_high: scored?.high ?? null,
        median_pitch_hz: summary.medianPitch,
        duration_seconds: duration,
        feedback_mode: mode,
        stage_kind: exercise?.stage_kind ?? null,
        self_rating: mode === 'blind' ? Math.max(1, Math.min(5, Math.round(heard))) : null,
      });
    };

    const week = Math.floor(day / 7);
    const drill =
      history === 'different exercise each week'
        ? ROTATION[week % ROTATION.length]
        : history === 'changed anchor'
          ? 'constant-pitch'
          : 'pitch-glide';
    // Half the learners begin with a Blind take, before any guided one: the retention check.
    if (blindFirst) await take(drill === 'pitch-glide' ? null : drill, 'blind');
    await take('sovte-warmup', 'guide');
    await take(drill, 'guide');
    await take('carryover-prompt', 'blind');
    // From day 120 the saved anchor moves half a semitone toward the band each week.
    if (history === 'changed anchor' && day >= 120 && day % 7 === 0) {
      const anchor = savedAnchor ?? library.profile.pitch_anchor_hz;
      if (anchor < band.low) savedAnchor = Math.round(shift(anchor, 0.5) * 10) / 10;
    }
  }
  sessions.reverse();
  practice.reverse();
  return { id, history, hearsPitch, sessions, practice, speech, truePitchSt };
}
