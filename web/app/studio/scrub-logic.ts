// New playhead time (seconds) for a scrubber keydown, or null when `key`
// isn't a seek key — the caller leaves the event alone so Tab and the like
// still work. ArrowLeft/ArrowRight nudge ±1 s (±5 s with Shift); ArrowUp/
// ArrowDown increment/decrement the same way per the WAI-ARIA slider pattern
// (a role="slider" conventionally maps Up→increase, Down→decrease), which
// also stops the page scrolling while the focused scrubber swallows the key;
// Home/End jump to the bounds. The result is always clamped to [0, duration],
// so repeated presses at either end stay pinned instead of running negative
// or past the recording. NaN/absent current time or duration read as 0. Pure:
// node-tested.
export function seekTimeFromKey(
  key: string,
  shiftKey: boolean,
  currentTime: number,
  duration: number
) {
  const dur = duration > 0 ? duration : 0;
  const cur = currentTime > 0 ? currentTime : 0;
  const step = shiftKey ? 5 : 1;
  let next;
  switch (key) {
    case 'ArrowLeft':
    case 'ArrowDown':
      next = cur - step;
      break;
    case 'ArrowRight':
    case 'ArrowUp':
      next = cur + step;
      break;
    case 'Home':
      next = 0;
      break;
    case 'End':
      next = dur;
      break;
    default:
      return null;
  }
  return Math.max(0, Math.min(dur, next));
}
