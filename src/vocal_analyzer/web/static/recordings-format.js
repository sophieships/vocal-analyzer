/*
 * Shared recording-card formatters — Home rows, the Studio library rail, and
 * the Studio header all describe the same saved session, so they must format
 * it identically. These were three hand-copied sets that had already drifted
 * (null/negative durations rendered differently per surface; medians rounded
 * via toFixed on one surface and Math.round on another, which disagree on
 * .5 edges). One copy, node-tested.
 *
 * Deliberately NOT here: the player-transport "00:00" clock and the timeline
 * axis labels — different display conventions (zero-padded minutes /
 * floored axis ticks), not recording-card language.
 *
 * Attaches to window in the browser / globalThis under Node (like
 * home-math.js / studio-logic.js).
 */
(function (root) {
  "use strict";

  // mm:ss ("3:29"). Negative durations clamp to 0 (an unclamped copy once
  // rendered "-1:59"); null/NaN return null so each surface picks its own
  // placeholder ("—" on Home, omitted in the rail).
  function clock(seconds) {
    if (seconds == null || isNaN(seconds)) return null;
    var s = Math.max(0, Math.round(seconds));
    return Math.floor(s / 60) + ":" + String(s % 60).padStart(2, "0");
  }

  // "Jun 7" (with the year when it differs from today's).
  function dateLabel(timestamp) {
    if (!timestamp) return null;
    var d = new Date(timestamp);
    if (isNaN(d.getTime())) return null;
    var opts = { month: "short", day: "numeric" };
    if (d.getFullYear() !== new Date().getFullYear()) opts.year = "numeric";
    try {
      return d.toLocaleDateString(undefined, opts);
    } catch (_err) {
      return null;
    }
  }

  // Session display name; saved live-mic takes all share the internal
  // "realtime-session.wav" filename — read as "Live session" (the date and
  // median distinguish takes).
  function displayName(session) {
    var raw = (session && (session.label || session.filename || session.id)) || "";
    return raw === "realtime-session.wav" ? "Live session" : raw;
  }

  // "median 189 Hz" — one rounding rule (Math.round) everywhere; toFixed(0)
  // on another surface could disagree by 1 Hz on the same recording.
  function medianHz(f0) {
    if (f0 == null || isNaN(f0)) return null;
    return "median " + Math.round(f0) + " Hz";
  }

  root.vaRecFormat = {
    clock: clock,
    dateLabel: dateLabel,
    displayName: displayName,
    medianHz: medianHz,
  };
})(typeof window !== "undefined" ? window : globalThis);
