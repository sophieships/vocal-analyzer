/*
 * Preferences store for the redesign — one source of truth on the client.
 *
 * Fetch-once, cache, subscribe/notify, and PATCH with an optimistic update +
 * server reconcile (on failure: revert + report, so a rejected 422 can't leave
 * the UI out of sync with the server). Every surface and the Settings page read
 * the same cached preferences and re-render when they change.
 *
 * Buildless vanilla JS. `window.vaPrefs` is the singleton store;
 * `window.vaCreatePrefsStore({ fetch, url, onError })` builds an isolated store
 * (used by tests and anywhere a custom transport is needed).
 */
(function (root) {
  "use strict";

  function defaultUrl(path) {
    if (root.apiClient && typeof root.apiClient.url === "function") {
      return root.apiClient.url(path);
    }
    return "/api/v1" + path;
  }

  function createStore(options) {
    options = options || {};
    var fetchFn = options.fetch || (typeof fetch !== "undefined" ? fetch : null);
    var urlFor = options.url || defaultUrl;
    var onError = options.onError || function () {};

    var state = null;
    var listeners = [];

    function notify() {
      // Isolate each subscriber: this store now drives heavy DOM re-renders
      // (Studio's renderStudio, the timeline repaint), so one throwing listener
      // must not freeze every later subscriber in the loop.
      for (var i = 0; i < listeners.length; i++) {
        try {
          listeners[i](state);
        } catch (err) {
          console.error("vaPrefs subscriber threw; continuing", err);
        }
      }
    }

    function get() {
      return state;
    }

    // Subscribe to changes. Fires immediately with the current state if loaded.
    // Returns an unsubscribe function.
    function subscribe(fn) {
      listeners.push(fn);
      if (state !== null) fn(state);
      return function unsubscribe() {
        var at = listeners.indexOf(fn);
        if (at !== -1) listeners.splice(at, 1);
      };
    }

    // Cache the in-flight (then resolved) load so every surface that awaits
    // prefs at boot shares ONE request: Home and Practice gate their first
    // paint on prefs being loaded, and app.js also kicks a load — without this
    // each would fire its own GET /preferences. Reset on failure so a later
    // call retries instead of returning a permanently-rejected promise.
    var loadPromise = null;
    function load() {
      if (loadPromise) return loadPromise;
      if (!fetchFn) return Promise.reject(new Error("no fetch available"));
      loadPromise = fetchFn(urlFor("/preferences"))
        .then(function (resp) {
          if (!resp.ok) throw new Error("Failed to load preferences (" + resp.status + ")");
          return resp.json();
        })
        .then(function (data) {
          state = data;
          notify();
          return state;
        })
        .catch(function (err) {
          loadPromise = null;
          throw err;
        });
      return loadPromise;
    }

    // Optimistic PATCH. `optimisticNext` (optional) is applied to the cache
    // immediately so the UI updates without waiting on the round-trip; on
    // success the server response reconciles the cache; on failure the cache
    // reverts to its prior value and `onError` is called with the error body.
    function patch(body, optimisticNext) {
      if (!fetchFn) return Promise.reject(new Error("no fetch available"));
      var previous = state;
      if (optimisticNext !== undefined && optimisticNext !== null) {
        state = optimisticNext;
        notify();
      }
      return fetchFn(urlFor("/preferences"), {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      })
        .then(function (resp) {
          if (!resp.ok) {
            return resp
              .json()
              .catch(function () {
                return { code: "error", error: "Request failed (" + resp.status + ")" };
              })
              .then(function (errBody) {
                var err = new Error(errBody.error || errBody.message || "Preferences update failed");
                err.body = errBody;
                err.status = resp.status;
                throw err;
              });
          }
          return resp.json();
        })
        .then(function (server) {
          state = server;
          notify();
          return state;
        })
        .catch(function (err) {
          // Revert the optimistic update and surface the failure.
          state = previous;
          notify();
          onError(err);
          throw err;
        });
    }

    return {
      load: load,
      get: get,
      subscribe: subscribe,
      patch: patch,
    };
  }

  root.vaCreatePrefsStore = createStore;
  root.vaPrefs = createStore();
})(typeof window !== "undefined" ? window : globalThis);
