import type { SessionSummary } from '../application/generated';
import type { Band, CompareSide, CompareModel } from './types';
import * as M from './timeline-math';
type ComparableSession = Pick<SessionSummary, 'method_versions' | 'headlines'>;
/*
 * Pure logic for Studio's Compare: whether a headline's method changed between the
 * two takes, the headline values, the overlay preparation and the compare deep-link
 * grammar, unit-testable without a DOM.
 *
 * Headlines are the denormalized session scalars served by GET /sessions
 * (SESSION_HEADLINE_KEYS): median pitch (f0), resonance (formant dispersion in
 * Hz — never a 0-100 score), and expressiveness (ST).
 */

  // True when the two sessions measured a headline metric with different
  // method versions (resolved per headline by the server), so their values
  // are not directly comparable.
export function methodChanged(a: ComparableSession | null | undefined, b: ComparableSession | null | undefined, key: string) {
    return a?.method_versions?.[key] !== b?.method_versions?.[key];
  }

  // A session's headline scalar for one metric, or null when absent/NaN.
export function headlineValue(session: ComparableSession | null | undefined, key: string) {
    const h = session && session.headlines;
    if (!h) return null;
    const v = h[key];
    return v == null || isNaN(v) ? null : Number(v);
  }

  // Prepare the width-independent contours once per take. Smoothing (the two
  // moving-median passes over the full recording) is separated from sampling
  // so theme and resize repaints skip it.
export function prepareOverlay(session: CompareSide | null | undefined) {
    const side = session;
    if (!side) return null;
    const data = side.timeline;
    const duration = Number(data?.duration || side.durationSeconds || 0);
    if (!(duration > 0)) return null;
    const contours = M.smoothContours(data || {}, side.resonance || null);
    return { duration: duration, pitch: contours.pitch, dispersion: contours.dispersion };
  }

  // Resample prepared contours for the current plot width. The normalized
  // duration remains attached so each take maps to the same 0–100% x-axis.
export function sampleOverlay(prepared: ReturnType<typeof prepareOverlay>, plotWidth: number) {
    if (!prepared) return null;
    const buckets = M.bucketCount(plotWidth);
    return {
      duration: prepared.duration,
      pitch: M.resampleToGrid(prepared.pitch, prepared.duration / buckets),
      dispersion: M.resampleToGrid(prepared.dispersion, prepared.duration / buckets),
    };
  }

export function parseTimestamp(session: {timestamp?: string | null} | null | undefined) {
    const t = Date.parse(session?.timestamp || "");
    return isNaN(t) ? null : t;
  }

  // Parse a compare deep-link arg "<idA>/vs/<idB>" -> { aId, bId } or null.
  // The ids are opaque; only the "/vs/" infix marks a compare link, so a plain
  // "#recordings/<id>" arg (no infix) returns null and loads as a single session.
export function parseCompareArg(arg: string | null | undefined) {
    if (arg == null) return null;
    const m = String(arg).match(/^(.+?)\/vs\/(.+)$/);
    if (!m) return null;
    const aId = m[1];
    const bId = m[2];
    if (!aId || !bId) return null;
    return { aId: aId, bId: bId };
  }

  // Build the hash body for a compare deep link (no leading '#').
export function compareArg(aId: string, bId: string) {
    return "recordings/" + aId + "/vs/" + bId;
  }

type OverlayGrid = NonNullable<ReturnType<typeof sampleOverlay>>['pitch'];

function valuesFromGrid(grid: OverlayGrid | null | undefined) {
  return grid ? grid.values.filter((v): v is number => v != null && !isNaN(v)) : [];
}

// The value range one overlay lane spans: both takes' values, the band, and for pitch the
// reference ranges. The ranges are a server-wide constant (results_view.FRONTEND_RANGES), so one
// side's copy covers both takes.
export function overlayBounds(model: CompareModel, laneKey: string, gridA: OverlayGrid | null | undefined, gridB: OverlayGrid | null | undefined, target: Band | null | undefined) {
  const vals = valuesFromGrid(gridA).concat(valuesFromGrid(gridB));
  const side = (model.a && model.a.ranges) || (model.b && model.b.ranges) || {};
  return M.laneBounds(vals, laneKey === "pitch" ? side.pitch : null, target);
}
