/*
 * Pure logic for the Home surface's activity stream — extracted from home.js
 * so the branchy delete/merge chain is node-testable without a DOM (per the
 * project convention: pure UI logic in window-attached *-logic.js modules).
 * Attaches to window in the browser and globalThis under Node (like
 * home-math.js), and carries no surface state — home.js owns state + render.
 */
(function (root) {
  "use strict";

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
  function linkedSessionId(sessionId, loadedIds) {
    if (!sessionId || !loadedIds) return null;
    var known = Array.isArray(loadedIds)
      ? loadedIds.indexOf(sessionId) !== -1
      : !!loadedIds[sessionId];
    return known ? sessionId : null;
  }

  // Throwable Error carrying the HTTP status, so the failure message can tell
  // an auth refusal (fix the key in Settings) apart from a failure worth
  // retrying — the #446 hardening semantics, preserved through the extraction.
  function httpError(status) {
    var e = new Error("HTTP " + status);
    e.status = status;
    return e;
  }

  // Message for a partial or total failure of the practice-row delete chain.
  // An auth refusal (401/403) routes through the SHARED vaAuthFetch copy first
  // (points at Settings → Remote access, #446) — retrying a refused key is
  // doomed, so the generic "try again" copy would mislead. For everything
  // else, recordDeleted distinguishes "the entry is already gone, only its
  // linked analysis failed" from "nothing was deleted": a partial failure must
  // not claim "couldn't delete the entry" when the entry is already gone.
  function deleteErrorMessage(recordDeleted, status) {
    var auth = root.vaAuthFetch ? root.vaAuthFetch.authErrorMessage(status) : null;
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
  // fetchFn is injected (window.fetch in the browser) so this is node-testable.
  function deletePracticeChain(fetchFn, api, rec, sessionId) {
    var recordDeleted = false;
    return fetchFn(api.deletePracticeRecord(rec.id), { method: "DELETE" })
      .then(function (resp) {
        if (!resp.ok && resp.status !== 404) throw httpError(resp.status);
        recordDeleted = true;
        if (!sessionId) return null; // orphaned/unlinked record: record only
        return fetchFn(api.deleteSession(sessionId), { method: "DELETE" }).then(
          function (sresp) {
            if (!sresp.ok && sresp.status !== 404) throw httpError(sresp.status);
          }
        );
      })
      .then(function () {
        return { recordDeleted: true };
      })
      .catch(function (cause) {
        var status = cause ? cause.status : undefined;
        var err = new Error(deleteErrorMessage(recordDeleted, status));
        err.status = status;
        err.recordDeleted = recordDeleted;
        err.cause = cause;
        throw err;
      });
  }

  // Screen-reader status line for the Recordings list's polite live region:
  // "N recordings, updated HH:MM". The list itself re-renders row-by-row on
  // every refresh, so a live region on the container would flood; this compact,
  // pluralized summary rides a separate status element and announces the size
  // and freshness instead. `date` is the refresh moment (a Date, or anything
  // Date accepts). Pure: node-tested.
  function recordingsStatus(count, date) {
    var n = count > 0 ? Math.floor(count) : 0;
    var noun = n === 1 ? "recording" : "recordings";
    var d = date instanceof Date ? date : new Date(date);
    var hh = String(d.getHours()).padStart(2, "0");
    var mm = String(d.getMinutes()).padStart(2, "0");
    return n + " " + noun + ", updated " + hh + ":" + mm;
  }

  root.vaHomeLogic = {
    linkedSessionId: linkedSessionId,
    httpError: httpError,
    deleteErrorMessage: deleteErrorMessage,
    deletePracticeChain: deletePracticeChain,
    recordingsStatus: recordingsStatus,
  };
})(typeof window !== "undefined" ? window : globalThis);
