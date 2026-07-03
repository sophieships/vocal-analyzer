/*
 * Shared per-job SSE watcher — one implementation of the "follow an analysis
 * job to its terminal state" consumer that app.js, home.js, and practice.js
 * each hand-copied. The copies had drifted: one parsed progress frames
 * unguarded (a keepalive/non-JSON frame threw inside the listener and froze
 * the status line mid-analysis), and only some capped native reconnects.
 *
 * watchJob(jobId, handlers) -> { close } | null (no EventSource/apiClient).
 *
 * handlers (all optional):
 *   onProgress(data) — parsed snapshot/progress frames; non-JSON frames are
 *     silently ignored (keepalives are part of the protocol, not an error).
 *   onDone()         — terminal success; the source is already closed.
 *   onError(info)    — info is one of:
 *       { transient: true }           native reconnect in flight (source open)
 *       { exhausted: true }           reconnect cap hit (source closed)
 *       { message, payload }          terminal server error (source closed);
 *                                     payload is the parsed frame or null.
 *   maxReconnects    — cap on payload-less native reconnects (default 10).
 *
 * Attaches to window in the browser / globalThis under Node.
 */
(function (root) {
  "use strict";

  function watchJob(jobId, handlers) {
    handlers = handlers || {};
    var api = root.apiClient;
    if (typeof EventSource === "undefined" || !api || !api.getJobEvents) return null;
    var source = new EventSource(api.getJobEvents(jobId));
    var maxReconnects = handlers.maxReconnects == null ? 10 : handlers.maxReconnects;
    var reconnects = 0;

    function onFrame(event) {
      if (!handlers.onProgress) return;
      var data;
      try {
        data = JSON.parse(event.data);
      } catch (_err) {
        return; // keepalive / non-JSON frame
      }
      handlers.onProgress(data);
    }
    source.addEventListener("snapshot", onFrame);
    source.addEventListener("progress", onFrame);
    source.addEventListener("done", function () {
      source.close();
      if (handlers.onDone) handlers.onDone();
    });
    source.addEventListener("error", function (event) {
      if (!event.data) {
        // Native transient reconnect (no payload). Let the browser retry,
        // capped so a permanently-dead server doesn't leave a zombie
        // connection and a row stuck on "Analyzing" forever.
        reconnects += 1;
        if (reconnects > maxReconnects) {
          source.close();
          if (handlers.onError) handlers.onError({ exhausted: true });
        } else if (handlers.onError) {
          handlers.onError({ transient: true });
        }
        return;
      }
      source.close();
      var payload = null;
      var message = "Analysis failed";
      try {
        payload = JSON.parse(event.data);
        message = (payload && (payload.message || payload.error)) || message;
      } catch (_err) {
        payload = null;
      }
      if (handlers.onError) handlers.onError({ message: message, payload: payload });
    });
    return { close: function () { source.close(); } };
  }

  root.vaJobEvents = { watchJob: watchJob };
})(typeof window !== "undefined" ? window : globalThis);
