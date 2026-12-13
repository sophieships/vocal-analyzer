/** Candidate comparison for calibrated A/B replays. Each entry covers 20 ms at the same
 * capture time in the live pitch and vowel streams. Only the pitch check runs in the app. */
import {
  createVoicingGate,
  pitchAmbiguous,
  liveState,
  median,
  percentile,
  type Band,
} from '../web/app/practice-logic';
import { contrastNote, noteRetry } from '../web/app/practice/contrast-note';
import type { Contracts } from '../web/app/application/contracts';
import type { SnapshotMatchReading } from '../web/app/application/vowel-snapshot';

type Frame = {
  pitch: number | null;
  match: Pick<SnapshotMatchReading, 'confidence' | 'shift_pct'> | null;
};

const minimumFrames = 15;
const spreadPct = 5;

/** Preserve the original sample offsets even when the pitch tracker abstains.
 * A 50 ms snapshot ends at the current hop. Shared-pitch matches arrive with
 * the delayed pitch itself, using a saved window with the same center. */
export function alignFrames(
  frames: Contracts['RealtimePacket']['frame'][],
  matches: (SnapshotMatchReading | null)[],
  shared: boolean,
  hopSeconds: number
) {
  const gate = createVoicingGate(2);
  const aligned: Frame[] = Array.from({ length: frames.length }, () => ({
    pitch: null,
    match: null,
  }));
  for (const [i, frame] of frames.entries()) {
    if (!gate.accept(frame.voiced) || pitchAmbiguous(frame) || frame.f0_hz == null) continue;
    const index = Math.round((frame.timestamp_s + 0.025) / hopSeconds) - 1;
    aligned[index] = { pitch: frame.f0_hz, match: matches[shared ? i : index] };
  }
  return aligned;
}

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

function reliableShift({ pitch, match }: Frame, note: Band) {
  if (match?.shift_pct == null || !Number.isFinite(match.shift_pct)) return null;
  if (match.confidence !== 'high' && match.confidence !== 'moderate') return null;
  return liveState(pitch, note) === 'in' ? match.shift_pct : null;
}

function spread(values: number[]) {
  return percentile(values, 0.75)! - percentile(values, 0.25)!;
}

function shifts(frames: ReturnType<typeof voiced>, note: Band) {
  const values: number[] = [];
  for (const frame of frames) {
    const shift = reliableShift(frame, note);
    if (shift != null) values.push(shift);
  }
  if (values.length < minimumFrames || values.length * 2 < frames.length) return 'support';
  if (spread(values) > spreadPct) return 'unstable';
  return median(values)!;
}

// Preserve clip offsets through gaps. Three 100 ms intervals fit in the shortest
// qualifying hold. Each interval needs a majority of its five frames in common.
function pairedShift(a: readonly Frame[], b: readonly Frame[], note: Band, longerVoiced: number) {
  const interval = minimumFrames / 3;
  const ratios: number[] = [];
  const end = Math.min(a.length, b.length);
  let matched = 0;
  for (let start = 0; start < end; start += interval) {
    const block: number[] = [];
    for (let i = start; i < Math.min(start + interval, end); i++) {
      const left = reliableShift(a[i], note);
      const right = reliableShift(b[i], note);
      if (left == null || right == null) continue;
      // Swapping the clips negates the log ratio and preserves its spread.
      block.push(Math.log1p(right / 100) - Math.log1p(left / 100));
    }
    if (block.length * 2 <= interval) continue;
    matched += block.length;
    ratios.push(median(block)!);
  }
  if (matched < minimumFrames || matched * 2 < longerVoiced) return 'support';
  // Across interval medians, the 75th percentile ratio must be within 5% of the 25th.
  if (spread(ratios) > Math.log1p(spreadPct / 100)) return 'unstable';
  return 100 * Math.expm1(median(ratios)!);
}

export function compareVowels(a: readonly Frame[], b: readonly Frame[], rule?: 'paired') {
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
  if (rule === 'paired') {
    const shiftPct = pairedShift(a, b, note, Math.max(first.length, second.length));
    if (typeof shiftPct === 'string') return retry(shiftPct);
    return { shiftPct, reason: null, retry: null };
  }
  const left = shifts(first, note);
  if (typeof left === 'string') return retry(left);
  const right = shifts(second, note);
  if (typeof right === 'string') return retry(right);
  // Both shifts are relative to the calibration glide. Express B relative to A instead.
  return { shiftPct: (100 * (right - left)) / (100 + left), reason: null, retry: null };
}
