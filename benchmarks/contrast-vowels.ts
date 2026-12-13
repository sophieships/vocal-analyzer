/** Candidate comparison for calibrated A/B replays. Each entry covers 20 ms at the same
 * capture time in the live pitch and vowel streams. Only the pitch check runs in the app. */
import { liveState, median, percentile, type Band } from '../web/app/practice-logic';
import { contrastNote, noteRetry } from '../web/app/practice/contrast-note';
import type { SnapshotMatchReading } from '../web/app/resonance-snapshot-engine';

type Frame = {
  pitch: number | null;
  match: Pick<SnapshotMatchReading, 'confidence' | 'shift_pct'> | null;
};

const prompts = {
  ...noteRetry,
  support: 'Calibrate again with a wider glide.',
  unstable: 'Keep each “ah” steady and try again.',
};

function retry(reason: keyof typeof prompts) {
  return { shiftPct: null, reason, retry: prompts[reason] };
}

function voiced(frames: readonly Frame[]) {
  return frames.filter(
    (frame): frame is Frame & { pitch: number } =>
      frame.pitch != null && Number.isFinite(frame.pitch) && frame.pitch > 0
  );
}

function shifts(frames: ReturnType<typeof voiced>, note: Band) {
  const values: number[] = [];
  for (const { pitch, match } of frames) {
    if (liveState(pitch, note) !== 'in' || match?.shift_pct == null) continue;
    if (match.confidence !== 'high' && match.confidence !== 'moderate') continue;
    if (Number.isFinite(match.shift_pct)) values.push(match.shift_pct);
  }
  if (values.length < 15 || values.length * 2 < frames.length) return 'support';
  if (percentile(values, 0.75)! - percentile(values, 0.25)! > 5) return 'unstable';
  return median(values)!;
}

export function compareVowels(a: readonly Frame[], b: readonly Frame[]) {
  const first = voiced(a);
  const second = voiced(b);
  const note = contrastNote(
    first.map((f) => f.pitch),
    first.length * 0.02
  );
  if (typeof note === 'string') return retry(note);
  const repeated = contrastNote(
    second.map((f) => f.pitch),
    second.length * 0.02,
    note
  );
  if (typeof repeated === 'string') return retry(repeated);
  const left = shifts(first, note);
  if (typeof left === 'string') return retry(left);
  const right = shifts(second, note);
  if (typeof right === 'string') return retry(right);
  // Both shifts are relative to the calibration glide. Express B relative to A instead.
  return { shiftPct: (100 * (right - left)) / (100 + left), reason: null, retry: null };
}
