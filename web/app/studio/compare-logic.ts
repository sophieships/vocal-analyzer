import type { SessionSummary } from '../application/generated';
import type { Band, Targets, CompareSide, CompareModel } from './types';
import * as M from './timeline-math';
type ComparableSession = Pick<SessionSummary, 'method_versions' | 'headlines'>;
/*
 * Pure logic for Studio's A/B compare mode — extracted so the pair-suggestion
 * heuristic, the headline delta math, and the compare deep-link grammar are
 * unit-testable without a DOM.
 *
 * Headlines are the denormalized session scalars served by GET /sessions
 * (SESSION_HEADLINE_KEYS): median pitch (f0), resonance (formant dispersion in
 * Hz — never a 0-100 score), and expressiveness (ST). Deltas read B relative to
 * A; goal direction is band-relative (moving toward the target band is progress
 * whether pitch climbs from below or eases from above), mirroring home-math's
 * deltaDirection so the two surfaces can never disagree about "better".
 */

  // The three headline metrics compared A/B, in display order. `target` maps to
  // the key in the served `targets` object so a band-relative direction can be
  // computed; resonance stays formant dispersion in Hz.
export const COMPARE_FIELDS = [
    { key: "f0", label: "Median pitch", unit: "Hz", digits: 0, target: "pitch" },
    {
      key: "formant_dispersion",
      label: "Resonance · formant dispersion",
      unit: "Hz",
      digits: 0,
      target: "resonance",
    },
    { key: "pitch_expressiveness", label: "Expressiveness", unit: "ST", digits: 1, target: "expressiveness" },
  ];

  // True when the two sessions measured a headline metric with different
  // method versions (resolved per headline by the server), so their values
  // are not directly comparable.
export function methodChanged(a: ComparableSession | null | undefined, b: ComparableSession | null | undefined, key: string) {
    return a?.method_versions?.[key] !== b?.method_versions?.[key];
  }

  // A session's headline scalar for one metric, or null when absent/NaN.
export function headlineValue(session: ComparableSession | null | undefined, key: string) {
    var h = session && session.headlines;
    if (!h) return null;
    var v = h[key];
    return v == null || isNaN(v) ? null : Number(v);
  }

  // Distance from a value to a {low, high} band (0 inside the band). A missing
  // or half band means "no band to be relative to" -> 0.
export function bandDistance(value: number, band: Band | null | undefined) {
    if (!band || band.low == null || band.high == null) return 0;
    if (value < band.low) return band.low - value;
    if (value > band.high) return value - band.high;
    return 0;
  }

  // Goal-direction of B relative to A against a target band:
  //   "toward" — B sits closer to (or inside) the band than A did (progress)
  //   "away"   — B sits farther from the band than A did (regression)
  //   "flat"   — no band, or no meaningful move, or an equal-distance shuffle
  // Direction ≠ arrow shape: for a feminization user a pitch drop below the band
  // is a regression even though the raw delta is negative.
export function deltaDirection(a: number | null | undefined, b: number | null | undefined, band: Band | null | undefined) {
    if (a == null || b == null) return "flat";
    if (Math.abs(b - a) < 0.05) return "flat";
    if (!band || band.low == null || band.high == null) return "flat";
    var now = bandDistance(b, band);
    var before = bandDistance(a, band);
    if (now < before) return "toward";
    if (now > before) return "away";
    return "flat";
  }

export function bandFor(targets: Targets | undefined, field: typeof COMPARE_FIELDS[number]) {
    var t = targets && field.target ? targets[field.target] : null;
    return t && t.low != null && t.high != null ? t : null;
  }

  // Headline delta rows for the A/B table. Each row carries the field metadata,
  // both sessions' values, the delta (b - a), and the band-relative direction.
  // A metric absent from BOTH sessions is dropped (nothing to compare); a
  // single-sided value still renders with a null delta so the present number
  // stays visible rather than vanishing.
export function headlineDeltas(sessionA: ComparableSession, sessionB: ComparableSession, targets?: Targets) {
    var rows: Array<{key: string; label: string; unit: string; digits: number; a: number | null; b: number | null; delta: number | null; methodMismatch: boolean; direction: string}> = [];
    COMPARE_FIELDS.forEach(function (field) {
      var a = headlineValue(sessionA, field.key);
      var b = headlineValue(sessionB, field.key);
      if (a == null && b == null) return;
      var methodMismatch = methodChanged(sessionA, sessionB, field.key);
      var delta = !methodMismatch && a != null && b != null ? b - a : null;
      rows.push({
        key: field.key,
        label: field.label,
        unit: field.unit,
        digits: field.digits,
        a: a,
        b: b,
        delta: delta,
        methodMismatch: methodMismatch,
        direction: delta == null ? "flat" : deltaDirection(a, b, bandFor(targets, field)),
      });
    });
    return rows;
  }

  // Prepare the width-independent contours once per take. Smoothing (the two
  // moving-median passes over the full recording) is separated from sampling
  // so theme and resize repaints skip it.
export function prepareOverlay(session: CompareSide | null | undefined) {
    var side = session;
    if (!side) return null;
    var data = side.timeline;
    var duration = Number(data?.duration || side.durationSeconds || 0);
    if (!(duration > 0)) return null;
    var contours = M.smoothContours(data || {});
    return { duration: duration, pitch: contours.pitch, dispersion: contours.dispersion };
  }

  // Resample prepared contours for the current plot width. The normalized
  // duration remains attached so each take maps to the same 0–100% x-axis.
export function sampleOverlay(prepared: ReturnType<typeof prepareOverlay>, plotWidth: number) {
    if (!prepared) return null;
    var buckets = M.bucketCount(plotWidth);
    return {
      duration: prepared.duration,
      pitch: M.resampleToGrid(prepared.pitch, prepared.duration / buckets),
      dispersion: M.resampleToGrid(prepared.dispersion, prepared.duration / buckets),
    };
  }

export function parseTimestamp(session: {timestamp?: string | null} | null | undefined) {
    var t = Date.parse(session?.timestamp || "");
    return isNaN(t) ? null : t;
  }

  // Parse a compare deep-link arg "<idA>/vs/<idB>" -> { aId, bId } or null.
  // The ids are opaque; only the "/vs/" infix marks a compare link, so a plain
  // "#studio/<id>" arg (no infix) returns null and loads as a single session.
export function parseCompareArg(arg: string | null | undefined) {
    if (arg == null) return null;
    var m = String(arg).match(/^(.+?)\/vs\/(.+)$/);
    if (!m) return null;
    var aId = m[1];
    var bId = m[2];
    if (!aId || !bId) return null;
    return { aId: aId, bId: bId };
  }

  // Build the hash body for a compare deep link (no leading '#').
export function compareArg(aId: string, bId: string) {
    return "studio/" + aId + "/vs/" + bId;
  }

type OverlayGrid = NonNullable<ReturnType<typeof sampleOverlay>>['pitch'];

function valuesFromGrid(grid: OverlayGrid | null | undefined) {
  return grid ? grid.values.filter((v): v is number => v != null && !isNaN(v)) : [];
}

// The value range one overlay lane spans: both takes' values, the band, and for pitch the
// reference ranges. The ranges are a server-wide constant (results_view.FRONTEND_RANGES), so one
// side's copy covers both takes.
export function overlayBounds(model: CompareModel, laneKey: string, gridA: OverlayGrid | null | undefined, gridB: OverlayGrid | null | undefined, target: Band | null | undefined) {
  var vals = valuesFromGrid(gridA).concat(valuesFromGrid(gridB));
  var side = (model.a && model.a.ranges) || (model.b && model.b.ranges) || {};
  return M.laneBounds(vals, laneKey === "pitch" ? side.pitch : null, target);
}
