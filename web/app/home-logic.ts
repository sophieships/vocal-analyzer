import { bandStatusText, distanceText, type BandStatus } from './band-status';
import { authErrorMessage } from './shared/auth-fetch';
import type { ApplicationOperations } from './application/operations';
class DeleteError extends Error {
  status?: number;
  recordDeleted?: boolean;
}

// Resolve a practice record's linked full-analysis session id. A record that
// saved a full analysis references it via session_id, but the row can only
// OPEN (and the delete chain can only cascade to) a session that is actually
// in the loaded list. When session_id points at a session that isn't loaded
// — still analyzing, failed, or beyond the page cursor — this returns null:
//   • mergedActivity leaves the practice row with no session to open, and
//   • deletePracticeChain deletes ONLY the record, leaving that session
//     untouched (deleting a session we never surfaced a row for would be a
//     silent orphan delete). This is the orphaned-session edge from #345,
//     made explicit here and covered by a node test.
export function linkedSessionId(sessionId: string | null | undefined, loadedIds: readonly string[] | Record<string, boolean> | null | undefined) {
  if (!sessionId || !loadedIds) return null;
  var known = Array.isArray(loadedIds)
    ? loadedIds.indexOf(sessionId) !== -1
    : !!(loadedIds as Record<string, boolean>)[sessionId];
  return known ? sessionId : null;
}

// Throwable Error carrying the HTTP status, so the failure message can tell
// an auth refusal (fix the key in Settings) apart from a failure worth
// retrying — the #446 hardening semantics, preserved through the extraction.
export function httpError(status: number) {
  var e = new DeleteError("HTTP " + status);
  e.status = status;
  return e;
}

// Message for a partial or total failure of the practice-row delete chain.
// An auth refusal (401/403) routes through the shared auth-fetch.ts copy first
// (points at Settings → Remote access, #446) — retrying a refused key is
// doomed, so the generic "try again" copy would mislead. For everything
// else, recordDeleted distinguishes "the entry is already gone, only its
// linked analysis failed" from "nothing was deleted": a partial failure must
// not claim "couldn't delete the entry" when the entry is already gone.
export function deleteErrorMessage(recordDeleted: boolean, status?: number) {
  var auth = authErrorMessage(status);
  if (auth) return auth;
  return recordDeleted
    ? "Removed the practice entry, but its full analysis couldn't be deleted" +
        " — try again from its own row."
    : "Couldn't delete the practice entry — try again.";
}

// Two resources, two steps: DELETE the practice record first, then — only
// when it links a LOADED session (sessionId already resolved via
// linkedSessionId) — DELETE that session. A 404 on either leg is tolerated:
// the resource is already gone, which is the goal. Resolves
// {recordDeleted: true} when the chain completes; rejects with an Error whose
// .message is the user-facing line (auth-aware via deleteErrorMessage),
// .status is the failing leg's HTTP status (undefined on a network error),
// and .recordDeleted flags which half ran — so the caller reports the right
// failure without knowing the fetch shape.
//
export async function deletePracticeChain(
  operations: Pick<ApplicationOperations, 'deletePracticeRecord' | 'deleteSession'>,
  record: { id: string }, sessionId: string | null,
) {
  let recordDeleted = false;
  async function remove(operation: () => Promise<void>) {
    try { await operation(); }
    catch (error) {
      if (!(error instanceof Error && 'status' in error && error.status === 404)) throw error;
    }
  }
  try {
    await remove(() => operations.deletePracticeRecord(record.id));
    recordDeleted = true;
    if (sessionId) await remove(() => operations.deleteSession(sessionId));
    return { recordDeleted: true };
  } catch (cause) {
    const status = cause instanceof Error && 'status' in cause && typeof cause.status === 'number'
      ? cause.status : undefined;
    const error = new DeleteError(deleteErrorMessage(recordDeleted, status), { cause });
    error.status = status;
    error.recordDeleted = recordDeleted;
    throw error;
  }
}

// Screen-reader status line for the Recordings list's polite live region:
// "N recordings, updated HH:MM". The list itself re-renders row-by-row on
// every refresh, so a live region on the container would flood; this compact,
// pluralized summary rides a separate status element and announces the size
// and freshness instead. `date` is the refresh moment (a Date, or anything
// Date accepts). Pure: node-tested.
export function recordingsStatus(count: number, date: Date | string | number) {
  var n = count > 0 ? Math.floor(count) : 0;
  var noun = n === 1 ? "recording" : "recordings";
  var d = date instanceof Date ? date : new Date(date);
  var hh = String(d.getHours()).padStart(2, "0");
  var mm = String(d.getMinutes()).padStart(2, "0");
  return n + " " + noun + ", updated " + hh + ":" + mm;
}


export type HomeMetric = 'pitch' | 'resonance' | 'expressiveness';
/**
 * One metric of the latest recording as Home words it, every number in the unit shown ("Hz",
 * "cm" or "ST"): the value, the previous recording's value, the band and the band status (its
 * state classified in the canonical unit, its side and distance in the shown one).
 */
export interface MetricRead {
  metric: HomeMetric;
  value: number | null;
  prior: number | null;
  band: { low: number; high: number } | null;
  status: BandStatus | null;
  unit: string;
}
export type DeltaKind = 'inside' | 'toward' | 'away' | 'steady' | 'plain';

/** A value with its unit: whole Hz, tenths of a centimetre or semitone ("223 Hz", "4.2 ST"). */
export function valueText(value: number, unit: string) {
  return (unit === 'Hz' ? Math.round(value) : value.toFixed(1)) + ' ' + unit;
}

function outside(value: number, band: { low: number; high: number }) {
  return value < band.low ? band.low - value : value > band.high ? value - band.high : 0;
}

/**
 * The change since the previous recording as distance to the band, without the recording it is
 * since: "21 Hz toward your band", "4 Hz further from your band", "moved inside", "steady".
 * Without a band it is the raw change ("11 Hz higher"). Null without both values.
 */
function deltaChange(read: MetricRead): { kind: DeltaKind; change: string } | null {
  if (read.value == null || read.prior == null) return null;
  if (!read.band) {
    var raw = distanceText(Math.abs(read.value - read.prior), read.unit);
    return { kind: 'plain', change: raw ? raw + (read.value > read.prior ? ' higher' : ' lower') : 'steady' };
  }
  var now = outside(read.value, read.band), before = outside(read.prior, read.band);
  if (now === 0 && before > 0) return { kind: 'inside', change: 'moved inside' };
  var moved = distanceText(Math.abs(before - now), read.unit);
  if (!moved) return { kind: 'steady', change: 'steady' };
  return now < before
    ? { kind: 'toward', change: moved + ' toward your band' }
    : { kind: 'away', change: moved + ' further from your band' };
}

/**
 * The change since the previous recording, as distance to the band: "21 Hz toward your band
 * since last time", "4 Hz further from your band since last time", "moved inside since last
 * time", "steady since last time". Without a band it is the raw change in plain words ("11 Hz
 * higher than last time"). `since` names the earlier recording ("9 Oct" in Compare). Null
 * without both values.
 */
export function deltaWords(read: MetricRead, since = 'last time'): { kind: DeltaKind; text: string } | null {
  var delta = deltaChange(read);
  if (!delta) return null;
  var raw = delta.kind === 'plain' && delta.change !== 'steady';
  return { kind: delta.kind, text: delta.change + (raw ? ' than ' : ' since ') + since };
}

function listText(names: string[]) {
  return names.length < 2 ? names.join('') : names.slice(0, -1).join(', ') + ' and ' + names[names.length - 1];
}

/** Items with the same key, in the order each key first appears. */
function grouped<T extends { metric: HomeMetric }>(items: T[], key: (item: T) => string): T[][] {
  var groups = new Map<string, T[]>();
  items.forEach(item => {
    var at = key(item);
    groups.set(at, [...(groups.get(at) || []), item]);
  });
  return [...groups.values()];
}

function names(group: Array<{ metric: HomeMetric }>) {
  return listText(group.map(item => item.metric));
}

/**
 * Home's headline about the latest recording: the status of every metric that has a band,
 * none dropped, metrics with the same phrase in one clause. "Your pitch and expressiveness sat
 * inside your bands; your resonance sat 46 Hz under your band." All inside: "Your pitch,
 * resonance and expressiveness all sat inside your bands." Tracking only (no band): "Your
 * pitch was 223 Hz and your resonance 1129 Hz." Null when there is nothing to say.
 */
export function headline(reads: MetricRead[]): string | null {
  var banded = reads.filter(read => read.status);
  if (!banded.length) {
    var named = reads.filter(read => read.value != null && read.metric !== 'expressiveness');
    if (!named.length) return null;
    return 'Your ' + named.map((read, i) => read.metric + (i ? ' ' : ' was ')
      + valueText(read.value as number, read.unit)).join(' and your ') + '.';
  }
  var phrased = banded.map(read => ({ metric: read.metric, phrase: bandStatusText(read.status as BandStatus, read.unit) }));
  var groups = grouped(phrased, item => item.phrase);
  var together = groups.length === 1 && banded.length > 1 ? (banded.length === 2 ? ' both' : ' all') : '';
  var text = groups.map(g => 'your ' + names(g) + together + ' sat '
    + (g.length > 1 ? g[0].phrase.replace(/your band$/, 'your bands') : g[0].phrase)).join('; ');
  return text.charAt(0).toUpperCase() + text.slice(1) + '.';
}

/**
 * The deltas as the clauses of one "Since last time" line: metrics with the same change named
 * together, as the headline groups them, each clause with its delta kind for the colour and
 * glyph. A change leads and "steady" comes last: "resonance 21 Hz toward your band", "pitch and
 * expressiveness steady". Steady with a band and without one share a clause, with the banded
 * kind. Empty when no metric has a delta.
 */
export function sinceLastTime(reads: MetricRead[]): Array<{ kind: DeltaKind; text: string }> {
  var deltas = reads.flatMap(read => {
    var delta = deltaChange(read);
    return delta ? [{ metric: read.metric, ...delta }] : [];
  });
  return grouped(deltas, delta => delta.change)
    .sort((a, b) => Number(a[0].change === 'steady') - Number(b[0].change === 'steady'))
    .map(g => ({ kind: (g.find(delta => delta.kind !== 'plain') || g[0]).kind, text: names(g) + ' ' + g[0].change }));
}

/**
 * The metric furthest outside its band, as a fraction of the nearer edge (the rule the session
 * plan uses), or null when every banded metric is inside.
 */
export function focusMetric(reads: MetricRead[]): HomeMetric | null {
  var best: HomeMetric | null = null, gap = 0;
  reads.forEach(read => {
    if (!read.status || !read.band || !read.status.distance) return;
    var share = read.status.distance / (read.status.side === 'under' ? read.band.low : read.band.high);
    if (share > gap) { gap = share; best = read.metric; }
  });
  return best;
}

/** "9 minutes" for stages that sum to 540 s; "1 minute" for 60 s. */
export function minutesText(stages: Array<{ durationS: number | null }>) {
  var minutes = Math.max(1, Math.round(stages.reduce((sum, stage) => sum + (stage.durationS || 0), 0) / 60));
  return minutes + (minutes === 1 ? ' minute' : ' minutes');
}

/**
 * What the Next card says: the session plan with its length and the metric it is for. Tracking
 * only, it offers the plan's phrase stage on its own. Null without a plan to offer.
 */
export function nextAction(
  plan: { title: string; stages: Array<{ stageKind: string; title: string; durationS: number | null }> } | null,
  reads: MetricRead[],
): { title: string; caption: string; sentence: string } | null {
  if (!plan) return null;
  if (!reads.some(read => read.band)) {
    var phrase = plan.stages.find(stage => stage.stageKind === 'phrase');
    return phrase ? { title: phrase.title, caption: minutesText([phrase]) + '.', sentence: 'Read one line aloud.' } : null;
  }
  var focus = focusMetric(reads);
  return {
    title: plan.title,
    caption: minutesText(plan.stages) + (focus ? ', for ' + focus : '') + '.',
    sentence: focus ? 'For ' + focus + ', the one furthest from your band.' : 'Your last recording sat inside every band.',
  };
}
