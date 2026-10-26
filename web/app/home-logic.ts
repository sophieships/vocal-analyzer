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

// "over 2 weeks" / "over 9 days" / "recently" for the practice-trend clause.
// Spans under two days read "recently" (no "over 1 days"); weeks only from a
// true fortnight so a 12-day span isn't overstated as "2 weeks".
export function trendSpanLabel(days: number) {
  if (!days || days < 2) return "recently";
  if (days < 14) return "over " + days + " days";
  return "over " + Math.round(days / 7) + " weeks";
}
