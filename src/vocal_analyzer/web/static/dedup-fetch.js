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

  // url -> { promise, until } — `until` is null while the request is in
  // flight (always shareable) and a timestamp while a ttlMs result is fresh.
  var entries = Object.create(null);

  // opts.ttlMs (default 0) keeps the RESOLVED value shareable for that long.
  // Boot scripts evaluate hundreds of ms apart, so a fast response can settle
  // before the next reader asks — pure in-flight coalescing missed those.
  // Reserve a ttl for resources that only change through writes this client
  // makes (e.g. /config; every PUT site calls invalidate); list-shaped data
  // that changes server-side (/sessions) must stay ttl-less so refreshes are
  // always fresh. Failures are never retained.
  function json(url, opts) {
    var ttlMs = (opts && opts.ttlMs) || 0;
    var existing = entries[url];
    if (existing && (existing.until === null || Date.now() < existing.until)) {
      return existing.promise;
    }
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
    var entry = { promise: promise, until: null };
    entries[url] = entry;
    promise.then(function () {
      if (entries[url] !== entry) return; // superseded — leave the newer one
      if (ttlMs > 0) entry.until = Date.now() + ttlMs;
      else delete entries[url];
    }, function () {
      if (entries[url] === entry) delete entries[url];
    });
    return promise;
  }

  // Drop an entry so the next json() re-fetches — call after a PUT/PATCH
  // that changes what the URL would return.
  function invalidate(url) {
    delete entries[url];
  }

  root.vaDedupFetch = { json: json, invalidate: invalidate };
})(typeof window !== "undefined" ? window : globalThis);
