/*
 * Attaches the optional shared-secret access key to mutating API requests.
 *
 * The documented tailscale-serve deployment can require a shared secret on
 * write requests (see docs/deploy/remote-access.md and web/security.py). The
 * server compares the `X-Vocal-Auth` header on every POST/PUT/PATCH/DELETE
 * under /api/; this module makes the bundled UI send it.
 *
 * The key is stored per-device in localStorage (the phone PWA and the Mac are
 * different clients, each configured once via Settings) — never round-tripped
 * through the server, so it is not the kind of shared preference that lives in
 * preferences.json. On a default localhost server the key is unset and this
 * wrapper attaches nothing: fetch behaves exactly as before.
 *
 * It works by wrapping window.fetch once, so every scattered mutating fetch
 * call site (uploads, practice-record saves, deletes, preference PATCHes) is
 * covered without threading a header through each one. The branchy decisions
 * are pure functions exported for node-testing without a DOM. Buildless
 * vanilla JS: attaches window.vaAuthFetch (and the same object on globalThis
 * under node).
 */
(function (root) {
  "use strict";

  var STORAGE_KEY = "va.remoteAuthKey";
  var HEADER = "X-Vocal-Auth";
  var MUTATING = ["POST", "PUT", "PATCH", "DELETE"];

  // Pathname of a request URL, tolerating relative ("/api/v1/jobs") and
  // absolute forms. The base is only used to parse relative inputs.
  function pathOf(url) {
    try {
      return new URL(String(url), "http://localhost").pathname;
    } catch (_err) {
      return String(url);
    }
  }

  // A mutating call to our own JSON API is the only thing that needs the key.
  // GETs, and anything outside /api/ (the static shell, /docs), are left alone.
  function isMutatingApiRequest(method, url) {
    var m = String(method || "GET").toUpperCase();
    if (MUTATING.indexOf(m) === -1) return false;
    return pathOf(url).indexOf("/api/") === 0;
  }

  // Return a new init with the auth header merged in, preserving any existing
  // headers whether they arrived as a plain object, a [k, v] array, or a
  // Headers instance. Never mutates the caller's init/headers.
  function withAuthHeader(init, key) {
    var next = Object.assign({}, init || {});
    var headers = next.headers;
    var merged = {};
    if (headers && typeof headers.forEach === "function" && !Array.isArray(headers)) {
      headers.forEach(function (value, name) { merged[name] = value; });
    } else if (Array.isArray(headers)) {
      headers.forEach(function (pair) { merged[pair[0]] = pair[1]; });
    } else if (headers && typeof headers === "object") {
      Object.assign(merged, headers);
    }
    merged[HEADER] = key;
    next.headers = merged;
    return next;
  }

  function methodOf(input, init) {
    if (init && init.method) return init.method;
    if (input && typeof input === "object" && input.method) return input.method;
    return "GET";
  }

  function urlOf(input) {
    if (typeof input === "string") return input;
    if (input && typeof input === "object" && input.url) return input.url;
    return "";
  }

  function getKey(win) {
    try {
      return (win.localStorage && win.localStorage.getItem(STORAGE_KEY)) || null;
    } catch (_err) {
      // localStorage can throw (private mode, disabled) — treat as no key.
      return null;
    }
  }

  function setKey(win, value) {
    try {
      var store = win.localStorage;
      if (!store) return;
      var trimmed = (value || "").trim();
      if (trimmed) store.setItem(STORAGE_KEY, trimmed);
      else store.removeItem(STORAGE_KEY);
    } catch (_err) {
      /* localStorage unavailable — nothing to persist */
    }
  }

  // The one shared user-facing message for an auth-refused write, so Practice,
  // Home, and Settings surface the same fix (the key field lives in Settings →
  // Remote access) instead of three drifting copies that blame the content or
  // suggest a doomed retry. Returns null for non-auth statuses so callers keep
  // their own error copy.
  function authErrorMessage(status) {
    if (status === 401) {
      return "This server needs your access key on writes — set it in "
        + "Settings → Remote access, then try again.";
    }
    if (status === 403) {
      return "Your access key was refused — update it in "
        + "Settings → Remote access, then try again.";
    }
    return null;
  }

  // Wrap win.fetch once. Idempotent: a second install() is a no-op, so a
  // re-evaluated bundle can't double-wrap.
  function install(win) {
    var original = win.fetch;
    if (typeof original !== "function" || original.__vaAuthWrapped) return;
    function wrapped(input, init) {
      var next = init;
      if (isMutatingApiRequest(methodOf(input, init), urlOf(input))) {
        var key = getKey(win);
        if (key) next = withAuthHeader(init, key);
      }
      return original.call(win, input, next);
    }
    wrapped.__vaAuthWrapped = true;
    win.fetch = wrapped;
  }

  root.vaAuthFetch = {
    STORAGE_KEY: STORAGE_KEY,
    HEADER: HEADER,
    isMutatingApiRequest: isMutatingApiRequest,
    withAuthHeader: withAuthHeader,
    getKey: getKey,
    setKey: setKey,
    authErrorMessage: authErrorMessage,
    install: install,
  };

  if (typeof window !== "undefined") install(window);
})(typeof window !== "undefined" ? window : globalThis);
