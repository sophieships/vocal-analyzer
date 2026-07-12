/*
 * Pure request-classification + cache policy for the app-shell service worker.
 *
 * Loaded two ways: by sw.js via importScripts (where the global is `self`), and
 * by the node unit tests (where it is `globalThis`). It touches no service-worker
 * APIs (caches / fetch / Response) so it can be reasoned about and tested without
 * a worker — sw.js is the thin imperative shell that acts on these decisions.
 *
 * CACHE-VERSION BUMP STORY: the cache name is versioned (`va-shell-<version>`).
 * Assets are cached network-first, so an online client always revalidates
 * against the server (the shell sends `Cache-Control: no-cache` + ETag) and dev
 * never gets a stale-JS-forever trap. The versioned cache only backs OFFLINE
 * loads. Bump CACHE_VERSION to force every client to abandon the old cache: the
 * worker's `activate` deletes any cache not in currentCaches(), so a stuck
 * offline snapshot from a previous deploy is dropped the next time a client
 * updates the worker.
 */
(function (root) {
  "use strict";

  var CACHE_VERSION = "v1";
  var SHELL_CACHE = "va-shell-" + CACHE_VERSION;

  // The caches this worker version owns; activate() deletes everything else.
  function currentCaches() {
    return [SHELL_CACHE];
  }

  // Decide how a fetch should be handled. Input is a plain object so it is
  // trivially testable: { method, url, origin, mode }.
  //   'bypass'   — do not touch: non-GET, cross-origin, or /api/* (REST, the
  //                job/realtime SSE streams, and the WebSocket upgrade). These
  //                must reach the server live and must never be cached.
  //   'navigate' — a full-page load: network-first, cached shell / offline card.
  //   'asset'    — same-origin static asset (JS/CSS/fonts/icons/manifest):
  //                network-first with the versioned cache as the offline fallback.
  function classifyRequest(request) {
    request = request || {};
    var method = request.method || "GET";
    if (method !== "GET") return "bypass";
    var parsed;
    try {
      parsed = new URL(request.url);
    } catch (_err) {
      return "bypass";
    }
    if (request.origin && parsed.origin !== request.origin) return "bypass";
    if (parsed.pathname.indexOf("/api/") === 0) return "bypass";
    if (request.mode === "navigate") return "navigate";
    return "asset";
  }

  // Only cache a real, same-origin 200. Opaque cross-origin responses and error
  // statuses must never poison the cache (a cached 404/500 would outlive the fix).
  function isCacheableResponse(response) {
    return !!(response && response.ok && (response.type === "basic" || response.type === "default"));
  }

  // The offline fallback for a navigation when nothing is cached yet (a cold
  // install that never reached the server). Fully self-contained — no external
  // assets — so it renders under the app's strict same-origin expectations even
  // with the Mac / tailscale host unreachable.
  var OFFLINE_HTML = [
    "<!DOCTYPE html>",
    '<html lang="en"><head><meta charset="utf-8">',
    '<meta name="viewport" content="width=device-width, initial-scale=1">',
    "<title>Vocal Analyzer — offline</title>",
    "<style>",
    "html,body{height:100%;margin:0}",
    "body{display:flex;align-items:center;justify-content:center;",
    "background:#0F1117;color:#ecedf1;",
    "font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;padding:24px}",
    ".card{max-width:22rem;text-align:center}",
    ".card h1{font-size:1.15rem;margin:0 0 .5rem}",
    ".card p{color:#9aa0ab;font-size:.9rem;line-height:1.5;margin:0 0 1.25rem}",
    ".card button{font:inherit;color:#0F1117;background:#e8b04b;border:0;",
    "border-radius:10px;padding:.6rem 1.1rem;cursor:pointer}",
    "</style></head><body>",
    '<div class="card">',
    "<h1>You're offline</h1>",
    "<p>Vocal Analyzer can't reach its server right now. Reconnect to the ",
    "network (or the machine running it) and try again.</p>",
    '<button type="button" onclick="location.reload()">Retry</button>',
    "</div></body></html>",
  ].join("");

  root.vaSwLogic = {
    CACHE_VERSION: CACHE_VERSION,
    SHELL_CACHE: SHELL_CACHE,
    currentCaches: currentCaches,
    classifyRequest: classifyRequest,
    isCacheableResponse: isCacheableResponse,
    OFFLINE_HTML: OFFLINE_HTML,
  };
})(typeof self !== "undefined" ? self : globalThis);
