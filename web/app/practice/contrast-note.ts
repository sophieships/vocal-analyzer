import { liveState, median, toleranceRange, type Band } from '../practice-logic';

export const noteRetry = {
  short: 'Hold each “ah” a little longer.',
  pitch: 'Repeat both sounds on the same note.',
};

function noteWindow(center: number) {
  const { low, high } = toleranceRange({ tolerance_unit: 'cents', tolerance: 100 }, center);
  // Reversing a one-semitone pair can round the reciprocal just past the edge.
  return { low: low - 1e-9, high: high + 1e-9 };
}

// The drill checks a repeated note, even when both pitches fit the wider profile band.
export function contrastNote(
  pitches: number[],
  voicedS: number,
  first?: Band | keyof typeof noteRetry
) {
  const center = median(pitches);
  if (center == null || voicedS < 0.3 - 1e-9) return 'short';
  if (typeof first === 'string') return first;
  const note = first ?? noteWindow(center);
  const matched = pitches.filter((pitch) => liveState(pitch, note) === 'in').length;
  if (liveState(center, note) !== 'in' || matched * 2 < pitches.length) return 'pitch';
  return (voicedS * matched) / pitches.length >= 0.3 - 1e-9 ? note : 'short';
}
