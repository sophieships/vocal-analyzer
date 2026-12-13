import { liveState, median, toleranceRange, type Band } from '../practice-logic';

export const noteRetry = {
  short: 'Hold each “ah” a little longer.',
  pitch: 'Repeat both sounds on the same note.',
};

// The drill checks a repeated note, even when both pitches fit the wider profile band.
export function contrastNote(pitches: number[], voicedS: number, first?: Band) {
  const center = median(pitches);
  if (center == null || voicedS < 0.3 - 1e-9) return 'short';
  const note = first ?? toleranceRange({ tolerance_unit: 'cents', tolerance: 100 }, center);
  const matched = pitches.filter((pitch) => liveState(pitch, note) === 'in').length;
  if (liveState(center, note) !== 'in' || matched * 2 < pitches.length) return 'pitch';
  return (voicedS * matched) / pitches.length >= 0.3 - 1e-9 ? note : 'short';
}
