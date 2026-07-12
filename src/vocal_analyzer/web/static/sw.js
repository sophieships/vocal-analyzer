/*
 * App-shell service worker.
 *
 * Served from /sw.js (StaticFiles mount at "/"), so its default scope is the
 * whole app ("/") — no Service-Worker-Allowed header needed. Registered from the
 * app shell (app.js), feature-detected and non-fatal.
 *
 * Policy (the decisions live in the pure sw-logic.js so they are node-tested):
 *   - NEVER cache /api/*, the SSE streams, or the realtime WebSocket — those are
 *     classified 'bypass' and left to the network untouched.
 *   - Navigations: network-first; cache a successful shell for offline reloads;
 *     fall back to the cached shell, then a self-contained offline card.
 *   - Static assets (JS/CSS/fonts/icons/manifest): network-first, refreshing a
 *     versioned cache on success, with the cache as the offline fallback.
 * Deliberately minimal: no push, no background sync, no precache manifest.
 * See sw-logic.js for the cache-version bump story.
 */
/* global importScripts, caches */
importScripts("sw-logic.js");

(function () {
  "use strict";

  var L = self.vaSwLogic;
  var SHELL_CACHE = L.SHELL_CACHE;

  self.addEventListener("install", function () {
    // No precache (keeps it dev-safe and minimal): the shell + its assets
    // populate the cache network-first on first load. Take over promptly so a
    // new worker version applies without a manual reload.
    self.skipWaiting();
  });

  self.addEventListener("activate", function (event) {
    event.waitUntil(
      (async function () {
        var keep = L.currentCaches();
        var names = await caches.keys();
        await Promise.all(
          names.map(function (name) {
            return keep.indexOf(name) === -1 ? caches.delete(name) : Promise.resolve();
          })
        );
        await self.clients.claim();
      })()
    );
  });

  self.addEventListener("fetch", function (event) {
    var request = event.request;
    var kind = L.classifyRequest({
      method: request.method,
      url: request.url,
      origin: self.location.origin,
      mode: request.mode,
    });
    if (kind === "bypass") return; // default network handling; never cached.
    if (kind === "navigate") {
      event.respondWith(handleNavigate(request));
      return;
    }
    event.respondWith(handleAsset(request));
  });

  // Refresh the cache from a good response — OUTSIDE the offline-fallback
  // failure domain. cache.put can reject for non-network reasons (storage
  // quota on an installed iOS PWA, most realistically); a fresh 200 must
  // still be served even when it can't be persisted, and the failure must
  // not masquerade as "offline". Fire-and-forget with a warn.
  function cachePut(request, response) {
    if (!L.isCacheableResponse(response)) return;
    var copy = response.clone();
    caches
      .open(SHELL_CACHE)
      .then(function (cache) { return cache.put(request, copy); })
      .catch(function (err) {
        console.warn("sw: cache write failed for", request.url, err);
      });
  }

  // Network-first, caching a good shell for offline reloads. Falls back to the
  // cached shell, then the self-contained offline card (never a browser error
  // page for the installed PWA). Only the fetch itself sits in the try: its
  // catch means "the network is unreachable", nothing else.
  async function handleNavigate(request) {
    var response;
    try {
      response = await fetch(request);
    } catch (_err) {
      var cached = await caches.match(request);
      if (cached) return cached;
      return new Response(L.OFFLINE_HTML, {
        status: 503,
        headers: { "Content-Type": "text/html; charset=utf-8" },
      });
    }
    cachePut(request, response);
    return response;
  }

  // Network-first: online is always current (the shell sends Cache-Control:
  // no-cache + ETag, so no stale-JS trap), the versioned cache is the offline
  // fallback, refreshed on every success. As above, only the fetch is in the
  // try — a rethrown error is always a genuine network failure.
  async function handleAsset(request) {
    var response;
    try {
      response = await fetch(request);
    } catch (err) {
      var cached = await caches.match(request);
      if (cached) return cached;
      throw err;
    }
    cachePut(request, response);
    return response;
  }
})();
