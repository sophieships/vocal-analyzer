/*
 * Pure keyboard math for the transport scrubber (the role="slider" seek
 * control in the Studio player bar) — extracted from app.js so the step /
 * clamp behavior is node-testable without a DOM (per the project convention:
 * pure UI logic in window-attached *-logic.js modules). Attaches to window in
 * the browser and globalThis under Node; carries no state — app.js owns the
 * element, the audio element, and the aria sync.
 */
(function (root) {
  "use strict";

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
  function seekTimeFromKey(key, shiftKey, currentTime, duration) {
    var dur = duration > 0 ? duration : 0;
    var cur = currentTime > 0 ? currentTime : 0;
    var step = shiftKey ? 5 : 1;
    var next;
    switch (key) {
      case "ArrowLeft":
      case "ArrowDown":
        next = cur - step;
        break;
      case "ArrowRight":
      case "ArrowUp":
        next = cur + step;
        break;
      case "Home":
        next = 0;
        break;
      case "End":
        next = dur;
        break;
      default:
        return null;
    }
    return Math.max(0, Math.min(dur, next));
  }

  root.vaScrubLogic = {
    seekTimeFromKey: seekTimeFromKey,
  };
})(typeof window !== "undefined" ? window : globalThis);
