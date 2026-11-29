/*
 * Where a value sits against a target band, and the words for it. Every
 * surface that states band status (Recordings, Progress, Practice) classifies through
 * bandStatus and words the result through bandStatusText, so the states and
 * the wording are the same everywhere. The rule and its numbers are in
 * docs/design/near-margin.md; margins and tolerances come from the analyzer
 * payloads (near_margins, band_edge_tolerances).
 */
import type { BandReading } from './components/status-pill';

type BandState = "in" | "edge" | "near" | "out";
type BandSide = "under" | "over";
export interface BandStatus { state: BandState; side: BandSide | null; distance: number }
export interface StatusBand { low?: number | null; high?: number | null }

// Metrics whose bands are in Hz: their near margin, in semitones, scales the
// edge frequency. Expressiveness is already in semitones and adds the margin.
const FREQUENCY_METRICS: Record<string, true> = { pitch: true, resonance: true };
const UNITS: Record<string, string> = { pitch: "Hz", resonance: "Hz", expressiveness: "ST" };
// Keeps an exact margin or tolerance inclusive under float error (6.2 - 6 > 0.2).
const EPSILON = 1e-9;

function finite(value: unknown): value is number {
  return typeof value === "number" && isFinite(value);
}

// How far beyond `edge`, on `side`, a value still reads near: the margin in the
// metric's own unit, never less than twice the published tolerance.
function nearReach(metric: string, edge: number, side: BandSide, marginSt?: number | null, tolerance?: number | null) {
  if (!finite(marginSt) || marginSt <= 0) return 0;
  let reach = marginSt;
  if (FREQUENCY_METRICS[metric]) {
    const ratio = Math.pow(2, marginSt / 12);
    reach = side === "under" ? edge - edge / ratio : edge * ratio - edge;
  }
  return finite(tolerance) && tolerance > 0 ? Math.max(reach, 2 * tolerance) : reach;
}

/**
 * Classify `value` against a {low, high} band, or null without a value or a
 * whole band. Inside the band (inclusive edges) it is "in"; within the
 * tolerance of either edge, on either side, "edge"; outside the band and within
 * the near margin of the nearer edge, "near"; further out, "out". `distance` is
 * how far the value is outside the band (0 inside it).
 */
export function bandStatus(
  metric: string,
  value: number | null | undefined,
  band: StatusBand | null | undefined,
  marginSt?: number | null,
  tolerance?: number | null,
): BandStatus | null {
  if (!finite(value) || !band || !finite(band.low) || !finite(band.high)) return null;
  const side: BandSide | null = value < band.low ? "under" : value > band.high ? "over" : null;
  const distance = side === "under" ? band.low - value : side === "over" ? value - band.high : 0;
  const nearest = Math.min(Math.abs(value - band.low), Math.abs(value - band.high));
  if (finite(tolerance) && tolerance > 0 && nearest <= tolerance + EPSILON) {
    return { state: "edge", side: side, distance: distance };
  }
  if (side === null) return { state: "in", side: null, distance: 0 };
  const edge = side === "under" ? band.low : band.high;
  const near = distance <= nearReach(metric, edge, side, marginSt, tolerance) + EPSILON;
  return { state: near ? "near" : "out", side: side, distance: distance };
}

/**
 * The effective near boundary of a band: each edge moved out by the reach at which a value
 * still reads near (bandStatus), so a value between the two numbers is in, at the edge or near.
 */
function nearBounds(metric: string, band: { low: number; high: number }, marginSt?: number | null, tolerance?: number | null) {
  return {
    low: band.low - nearReach(metric, band.low, "under", marginSt, tolerance),
    high: band.high + nearReach(metric, band.high, "over", marginSt, tolerance),
  };
}

/**
 * A value read against a band, as the band-scale and the live gauge draw it: the pill state (at
 * the edge reads in from inside the band and near from outside it), the side the value is off,
 * the status phrase and the band's near boundary. Without a band the state is "none" and the text
 * is `noBand`; without a value the text is empty.
 */
export function bandReading(
  metric: string, value: number | null, band: { low: number; high: number } | null, unit: string,
  opts: { marginSt?: number | null; tolerance?: number | null; approx?: boolean; noBand?: string } = {},
): BandReading {
  if (!band) return { state: "none", side: null, text: opts.noBand ?? "no band", near: null };
  const near = nearBounds(metric, band, opts.marginSt, opts.tolerance);
  const status = bandStatus(metric, value, band, opts.marginSt, opts.tolerance);
  if (!status) return { state: "none", side: null, text: "", near: near };
  const state = status.state === "edge" ? (status.side === null ? "in" : "near") : status.state;
  return { state: state, side: status.side, text: bandStatusText(status, unit, opts.approx), near: near };
}

/** A band's width in semitones, or null when it is not a valid band. */
export function bandWidthSt(metric: string, band: StatusBand | null | undefined) {
  if (!band || !finite(band.low) || !finite(band.high) || !(band.low < band.high)) return null;
  if (!FREQUENCY_METRICS[metric]) return band.high - band.low;
  if (band.low <= 0) return null;
  return 12 * Math.log2(band.high / band.low);
}

/** The unit a metric's band is in: "Hz" for pitch and resonance, "ST" for expressiveness. */
/**
 * The distance as words in `unit`: "15 Hz", "0.3 ST", "0.2 cm", or null when
 * it rounds to zero. Hz rounds to whole numbers, other units to a tenth.
 * `approx` (low confidence) puts "about" before the number.
 */
export function distanceText(distance: number, unit: string, approx?: boolean) {
  const rounded = unit === "Hz" ? Math.round(distance) : Math.round(distance * 10) / 10;
  if (rounded === 0) return null;
  return (approx ? "about " : "") + rounded + (unit ? " " + unit : "");
}

/**
 * The status line for a classified value: "inside your band", "at the edge of
 * your band", "near your band, 15 Hz under", "46 Hz under your band". A
 * distance that rounds to zero reads "just under". Low confidence (`approx`)
 * adds "about" to the number and leaves the state alone.
 */
export function bandStatusText(status: BandStatus, unit: string, approx?: boolean) {
  if (status.state === "in") return bandSideText(null);
  if (status.state === "edge") return "at the edge of your band";
  const amount = distanceText(status.distance, unit, approx);
  if (status.state === "near") return "near your band, " + (amount || "just") + " " + status.side;
  return (amount || "just") + " " + bandSideText(status.side);
}

/** Where a value sat against the band, without a distance: "inside your band", "under your band". */
function bandSideText(side: BandSide | null) {
  return side ? side + " your band" : "inside your band";
}
