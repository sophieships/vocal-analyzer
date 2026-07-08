/*
 * Deduped GET-as-JSON — concurrent requests for the same URL share one fetch.
 *
 * The redesigned shell has several modules that independently need the same
 * resource in the same boot tick (GET /sessions: Home, the Studio library
 * rail; GET /config: the analyzer defaults form, the gender-prefs resolver).
 * Each kept its own fetch, so one page load fired the same request three
 * times — and every "refresh everything" event (job done, delete) fanned out
 * again. This helper collapses those bursts: while a GET for a URL is in
 * flight, every caller receives the same promise; once it settles the entry
 * is dropped, so a later call fetches fresh (no staleness semantics to
 * reason about — this is request coalescing, not a cache).
 *
 * json(url) -> Promise<parsed JSON>. A non-2xx response rejects with an
 * Error carrying `status`, so callers keep their own error handling.
 *
 * Buildless vanilla JS. Attaches window.vaDedupFetch in the browser and the
 * same object on globalThis under Node (so it is unit-testable).
 */
(function (root) {
  "use strict";

  var inflight = Object.create(null);

  function json(url) {
    if (inflight[url]) return inflight[url];
    var fetchFn = root.fetch;
    if (typeof fetchFn !== "function") {
      return Promise.reject(new Error("no fetch available"));
    }
    var promise = fetchFn(url).then(function (resp) {
      if (!resp.ok) {
        var err = new Error("GET " + url + " failed (" + resp.status + ")");
        err.status = resp.status;
        throw err;
      }
      return resp.json();
    });
    // Drop the entry on settle (not in a .then chained for callers): the next
    // call after resolution re-fetches, while everyone in this burst still
    // holds the same promise object.
    var clear = function () { delete inflight[url]; };
    promise.then(clear, clear);
    inflight[url] = promise;
    return promise;
  }

  root.vaDedupFetch = { json: json };
})(typeof window !== "undefined" ? window : globalThis);
