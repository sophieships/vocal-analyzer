/*
 * Gender-coding preference resolver — one source of truth on the client.
 *
 * The GLOBAL default lives in config.toml (show_classification, GET/PUT
 * /config); each surface may pin an exception in preferences.json
 * (surface_display[surface].gender_coding: inherit|on|off) through the shared
 * vaPrefs store. effective(surface) resolves override-then-global, so Home
 * and Studio can never disagree about what "on" means (they used to read two
 * unrelated sources: /config on Home, payload inference on Studio).
 *
 * Read side: ready() loads config + prefs once (cached; a config failure
 * leaves the global UNKNOWN — effective() then returns null and callers keep
 * their legacy fallback). subscribe(fn) fires on any change.
 * Write side: setSurface(surface, mode) PATCHes the per-surface override
 * (optimistic, via vaPrefs). setGlobal(on) PUTs config AND resets every
 * surface override back to inherit — a Settings change visibly applies
 * everywhere until the user pins a new page-level exception.
 *
 * Buildless vanilla JS. `window.vaGenderPrefs` is the singleton;
 * `window.vaCreateGenderPrefs({ fetch, prefs, configUrl })` builds an
 * isolated instance (used by node tests).
 */
(function (root) {
  "use strict";

  var SURFACES = ["home", "studio", "practice"];

  // Pure: the surface override wins when pinned; inherit follows the global.
  // A null/undefined global (config never loaded) stays unknown (null) so
  // callers can fall back instead of guessing.
  function resolve(overrideMode, globalOn) {
    if (overrideMode === "on") return true;
    if (overrideMode === "off") return false;
    if (globalOn === null || globalOn === undefined) return null;
    return globalOn !== false;
  }

  function createResolver(options) {
    options = options || {};
    var fetchFn = options.fetch || (typeof fetch !== "undefined" ? fetch : null);
    var prefs = options.prefs || root.vaPrefs;
    var configUrl = options.configUrl || function () {
      return root.apiClient && typeof root.apiClient.getConfig === "function"
        ? root.apiClient.getConfig()
        : "/api/v1/config";
    };

    var globalOn = null; // unknown until /config answers
    var listeners = [];

    function notify() {
      // Isolate each subscriber: gender-coding flips now drive heavy DOM
      // re-renders (Studio renderStudio, the timeline repaint), so one throwing
      // listener must not freeze every later subscriber in the loop.
      for (var i = 0; i < listeners.length; i++) {
        try {
          listeners[i]();
        } catch (err) {
          console.error("vaGenderPrefs subscriber threw; continuing", err);
        }
      }
    }

    function subscribe(fn) {
      listeners.push(fn);
      var unsubPrefs = prefs && prefs.subscribe ? prefs.subscribe(function () { fn(); }) : null;
      return function unsubscribe() {
        var at = listeners.indexOf(fn);
        if (at !== -1) listeners.splice(at, 1);
        if (unsubPrefs) unsubPrefs();
      };
    }

    // GET /config as JSON. The browser singleton goes through the shared
    // deduper so the boot read is one request with app.js' defaults form; an
    // injected fetch (node tests / custom transports) keeps the direct path.
    // Both shapes land in loadGlobal's cfg-or-null contract: the deduper
    // rejects on non-2xx, which the catch below already maps to a retry.
    function fetchConfig() {
      if (!options.fetch && root.vaDedupFetch) {
        return root.vaDedupFetch.json(configUrl(), { ttlMs: 5000 });
      }
      if (!fetchFn) return Promise.resolve(null);
      return fetchFn(configUrl()).then(function (r) { return r.ok ? r.json() : null; });
    }

    var configPromise = null;
    function loadGlobal() {
      if (configPromise) return configPromise;
      configPromise = fetchConfig()
        .then(function (cfg) {
          if (cfg) {
            globalOn = cfg.show_classification !== false;
            notify();
          } else {
            configPromise = null; // retry on the next ready()
          }
          return globalOn;
        })
        .catch(function () {
          configPromise = null; // retry on the next ready()
          return null;
        });
      return configPromise;
    }

    // One boot barrier for surfaces that render synchronously from the cache.
    // Never rejects: an unreachable /config or prefs just leaves the caches
    // unknown/empty and effective() returns null.
    function ready() {
      var prefsLoad = prefs && prefs.load
        ? prefs.load().catch(function () { return null; })
        : Promise.resolve(null);
      return Promise.all([loadGlobal(), prefsLoad]).then(function () { return null; });
    }

    function overrideMode(surface) {
      var state = prefs && prefs.get ? prefs.get() : null;
      var sd = state && state.surface_display;
      var entry = sd && sd[surface];
      var mode = entry && entry.gender_coding;
      return mode === "on" || mode === "off" ? mode : "inherit";
    }

    function globalDefault() { return globalOn; }

    function effective(surface) {
      return resolve(overrideMode(surface), globalOn);
    }

    // Pin (or clear) one surface's exception. Optimistic through vaPrefs.
    // The PATCH names only gender_coding — the server merges per field, so a
    // pin (or an inherit reset) can never wipe the surface's other stored
    // display prefs (e.g. Practice's feedback_mode; a null body cleared the
    // whole entry).
    function setSurface(surface, mode) {
      if (!prefs || !prefs.patch) return Promise.reject(new Error("no prefs store"));
      var body = {};
      body[surface] = { gender_coding: mode };
      var current = prefs.get();
      var optimistic;
      if (current) {
        optimistic = JSON.parse(JSON.stringify(current));
        var sd = optimistic.surface_display || {};
        var entry = sd[surface] || {};
        entry.gender_coding = mode; // merge — keep the entry's other fields
        sd[surface] = entry;
        optimistic.surface_display = sd;
      }
      return prefs.patch({ surface_display: body }, optimistic);
    }

    // Change the global default (config.toml) and clear every page exception:
    // "turn it off in Settings and it stays off unless a page pins it again".
    function setGlobal(on) {
      if (!fetchFn) return Promise.reject(new Error("no fetch available"));
      return fetchFn(configUrl(), {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ show_classification: !!on }),
      }).then(function (r) {
        if (!r.ok) throw new Error("config save failed (" + r.status + ")");
        globalOn = !!on;
        // Drop the deduper's ttl'd /config entry — the flip changed it.
        if (root.vaDedupFetch) root.vaDedupFetch.invalidate(configUrl());
        notify();
        // Reset every surface's gender override to inherit — per field, so
        // the reset touches ONLY gender_coding and other stored surface
        // display prefs (Practice's feedback_mode) survive the Settings flip.
        var clears = {};
        SURFACES.forEach(function (s) { clears[s] = { gender_coding: "inherit" }; });
        var current = prefs && prefs.get ? prefs.get() : null;
        var optimistic;
        if (current) {
          optimistic = JSON.parse(JSON.stringify(current));
          var sd = optimistic.surface_display || {};
          SURFACES.forEach(function (s) {
            var entry = sd[s] || {};
            entry.gender_coding = "inherit";
            sd[s] = entry;
          });
          optimistic.surface_display = sd;
        }
        if (!prefs || !prefs.patch) return null;
        // The override reset is best-effort: the global flip already landed,
        // and a failed PATCH leaves only stale exceptions (visible + fixable
        // per page), not a lost setting.
        return prefs.patch({ surface_display: clears }, optimistic).catch(function () { return null; });
      });
    }

    return {
      resolve: resolve,
      ready: ready,
      subscribe: subscribe,
      effective: effective,
      overrideMode: overrideMode,
      globalDefault: globalDefault,
      setSurface: setSurface,
      setGlobal: setGlobal,
    };
  }

  root.vaCreateGenderPrefs = createResolver;
  root.vaGenderPrefs = createResolver();
})(typeof window !== "undefined" ? window : globalThis);
