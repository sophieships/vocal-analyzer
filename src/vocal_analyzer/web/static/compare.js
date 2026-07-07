/*
 * Studio A/B compare view — the "make progress audible" surface.
 *
 * Additive DOM: this module owns a dedicated `#studio-compare` section it
 * inserts into the Studio main column on demand and removes on close. It never
 * touches the single-session detail pane (studio.js / timeline / transcript) —
 * app.js hides those panes while compare is active and restores them after, so
 * the golden DOM snapshot of the single-session render is unaffected.
 *
 * The view carries three things: an instant A/B playback switcher (two audio
 * elements, only one plays; switching preserves the position fraction so you
 * hear the same moment in each take), a headline delta table (pitch /
 * dispersion / expressiveness from each take's stored headlines, direction
 * band-relative via vaCompareLogic), and each take's verdict line.
 *
 * DOM is built with createElement/textContent/setAttribute (security hook);
 * the pure pairing + delta math lives in compare-logic.js (window.vaCompareLogic)
 * and is node-tested without a DOM.
 */
(function () {
  "use strict";

  var C = window.vaCompareLogic;
  var L = window.vaStudioLogic;

  function el(tag, opts) {
    var n = document.createElement(tag);
    opts = opts || {};
    if (opts.class) n.className = opts.class;
    if (opts.text != null) n.textContent = String(opts.text);
    if (opts.style) n.setAttribute("style", opts.style);
    if (opts.attrs) Object.keys(opts.attrs).forEach(function (k) { n.setAttribute(k, opts.attrs[k]); });
    if (opts.on) Object.keys(opts.on).forEach(function (e) { n.addEventListener(e, opts.on[e]); });
    (opts.children || []).forEach(function (c) { if (c) n.appendChild(c); });
    return n;
  }

  function fmt(value, digits) {
    if (value == null || isNaN(value)) return "—";
    return Number(value).toFixed(digits == null ? 0 : digits);
  }

  function formatClock(seconds) {
    if (seconds == null || isNaN(seconds)) return "00:00";
    var m = Math.floor(seconds / 60);
    var s = Math.floor(seconds % 60);
    return String(m).padStart(2, "0") + ":" + String(s).padStart(2, "0");
  }

  // Module state: the mounted container + the active model, so isActive()/
  // involves() can answer app.js's delete + route bookkeeping.
  var host = null;
  var state = null; // { model, audios: {a, b}, activeKey, ... }

  function teardownAudio() {
    if (!state || !state.audios) return;
    ["a", "b"].forEach(function (key) {
      var au = state.audios[key];
      if (!au) return;
      try { au.pause(); } catch (_e) { /* already gone */ }
      au.src = "";
    });
  }

  function clear() {
    teardownAudio();
    if (host && host.parentNode) host.parentNode.removeChild(host);
    host = null;
    state = null;
  }

  function isActive() { return !!state; }

  function involves(sessionId) {
    if (!state || !state.model) return false;
    return state.model.a.id === sessionId || state.model.b.id === sessionId;
  }

  // ── one row of the headline delta table ─────────────────────────────────────
  function deltaCell(value, digits) {
    return el("td", { class: "cmp-num mono", text: value == null ? "—" : fmt(value, digits) });
  }

  function deltaBadge(row) {
    if (row.delta == null) return el("td", { class: "cmp-num mono text-fog2", text: "—" });
    var sign = row.delta > 0 ? "+" : "";
    // Direction, not arrow shape, colours the badge: mint (.delta-up) = toward
    // the band (progress), amber = away (regression), plain when flat / no
    // band. A compare read is information, not a failure verdict — never rust.
    var tone = row.direction === "toward" ? "delta-up"
      : row.direction === "away" ? "text-amber" : "text-fog";
    return el("td", {
      class: "cmp-num mono " + tone,
      text: sign + fmt(row.delta, row.digits) + " " + row.unit,
    });
  }

  function deltaTable(model) {
    var rows = C.headlineDeltas(model.a, model.b, model.targets);
    var body = el("tbody");
    rows.forEach(function (row) {
      body.appendChild(el("tr", {
        children: [
          el("th", { class: "cmp-metric", attrs: { scope: "row" }, children: [
            el("span", { class: "text-fog", text: row.label }),
          ] }),
          deltaCell(row.a, row.digits),
          deltaCell(row.b, row.digits),
          deltaBadge(row),
        ],
      }));
    });
    if (!rows.length) {
      body.appendChild(el("tr", { children: [
        el("td", { class: "text-fog2 text-sm", attrs: { colspan: "4" }, text: "No shared headline metrics to compare." }),
      ] }));
    }
    return el("table", { class: "cmp-table w-full", children: [
      el("thead", { children: [
        el("tr", { children: [
          el("th", { class: "cmp-metric", attrs: { scope: "col" }, text: "Metric" }),
          el("th", { class: "cmp-num", attrs: { scope: "col" }, text: "Take A" }),
          el("th", { class: "cmp-num", attrs: { scope: "col" }, text: "Take B" }),
          el("th", { class: "cmp-num", attrs: { scope: "col" }, text: "Δ B−A" }),
        ] }),
      ] }),
      body,
    ] });
  }

  // ── A/B playback switcher ───────────────────────────────────────────────────
  function activeAudio() { return state && state.audios ? state.audios[state.activeKey] : null; }

  function updateTransport() {
    var au = activeAudio();
    if (!state) return;
    var cur = au ? au.currentTime || 0 : 0;
    var dur = au ? au.duration || 0 : 0;
    if (state.timeEl) state.timeEl.textContent = formatClock(cur) + " / " + formatClock(dur);
    if (state.fillEl) {
      var frac = dur > 0 ? Math.max(0, Math.min(1, cur / dur)) : 0;
      state.fillEl.style.width = (frac * 100).toFixed(2) + "%";
    }
  }

  function setPlayIcon(playing) {
    if (state && state.playBtn) state.playBtn.textContent = playing ? "❙❙" : "▶";
  }

  function playActive() {
    var au = activeAudio();
    if (!au || !au.src) return;
    au.play().then(function () { setPlayIcon(true); }).catch(function () { setPlayIcon(false); });
  }

  function pauseActive() {
    var au = activeAudio();
    if (au) au.pause();
    setPlayIcon(false);
  }

  function togglePlay() {
    var au = activeAudio();
    if (!au || !au.src) return;
    if (au.paused) playActive();
    else pauseActive();
  }

  // Switch takes without losing your place: capture the current position as a
  // fraction of the take's duration, pause it, then seek the other take to the
  // same fraction and resume iff we were playing. Hearing the same *moment* in
  // both takes is the whole point of the switcher.
  function switchTo(key) {
    if (!state || key === state.activeKey) return;
    var cur = activeAudio();
    var next = state.audios[key];
    var wasPlaying = !!(cur && !cur.paused);
    var frac = 0;
    if (cur && cur.duration > 0) frac = cur.currentTime / cur.duration;
    if (cur) cur.pause();
    state.activeKey = key;
    if (next && next.duration > 0) {
      try { next.currentTime = frac * next.duration; } catch (_e) { /* not seekable yet */ }
    }
    syncSwitchButtons();
    updateTransport();
    if (wasPlaying) playActive();
    else setPlayIcon(false);
  }

  function syncSwitchButtons() {
    if (!state || !state.switchBtns) return;
    ["a", "b"].forEach(function (key) {
      var btn = state.switchBtns[key];
      if (!btn) return;
      var on = key === state.activeKey;
      btn.classList.toggle("on", on);
      btn.setAttribute("aria-pressed", on ? "true" : "false");
    });
  }

  function buildAudio(model, key) {
    var side = model[key];
    var au = document.createElement("audio");
    au.preload = "metadata";
    au.setAttribute("data-compare-audio", key);
    if (side.hasAudio && side.audioUrl) au.src = side.audioUrl;
    au.addEventListener("timeupdate", function () { if (state && key === state.activeKey) updateTransport(); });
    au.addEventListener("loadedmetadata", function () { if (state && key === state.activeKey) updateTransport(); });
    au.addEventListener("ended", function () { if (state && key === state.activeKey) setPlayIcon(false); });
    return au;
  }

  function transport(model) {
    var switchBtns = {};
    function switchButton(key, label) {
      // Plain `.seg` buttons (like the timeline zoom control): the shared
      // `.seg button.on` styling marks the active take, toggled below.
      var btn = el("button", {
        class: key === "b" ? "on" : "",
        attrs: { type: "button", "aria-pressed": key === "b" ? "true" : "false" },
        text: label,
        on: { click: function () { switchTo(key); } },
      });
      switchBtns[key] = btn;
      return btn;
    }
    var playBtn = el("button", {
      class: "play-btn",
      text: "▶",
      attrs: { type: "button", title: "Play/Pause", "aria-label": "Play or pause" },
      on: { click: togglePlay },
    });
    var timeEl = el("span", { class: "time-display mono text-xs text-fog2", text: "00:00 / 00:00" });
    var fillEl = el("i");
    var scrub = el("div", {
      class: "scrub flex-1",
      attrs: { role: "slider", tabindex: "0", "aria-label": "Seek within take" },
      children: [fillEl, el("b")],
      on: {
        click: function (e) {
          var au = activeAudio();
          if (!au || !(au.duration > 0)) return;
          var rect = scrub.getBoundingClientRect();
          if (rect.width <= 0) return;
          var f = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
          au.currentTime = f * au.duration;
          updateTransport();
        },
      },
    });
    state.playBtn = playBtn;
    state.timeEl = timeEl;
    state.fillEl = fillEl;
    state.switchBtns = switchBtns;
    var noAudio = !model.a.hasAudio && !model.b.hasAudio;
    var bar = el("div", { class: "cmp-transport flex items-center gap-4", children: [
      playBtn,
      el("div", { class: "seg", attrs: { role: "group", "aria-label": "Choose take" }, children: [
        switchButton("a", "Take A"),
        switchButton("b", "Take B"),
      ] }),
      el("div", { class: "cmp-scrub flex-1 flex items-center gap-3 min-w-0", children: [timeEl, scrub] }),
    ] });
    if (noAudio) {
      playBtn.disabled = true;
      scrub.classList.add("disabled");
      timeEl.textContent = "no audio";
    }
    return bar;
  }

  function takeCard(model, key) {
    var side = model[key];
    var verdict = L ? L.verdictText(side.metrics || []) : "";
    var meta = [key === "a" ? "Take A" : "Take B"];
    if (side.dateLabel) meta.push(side.dateLabel);
    var dur = formatClock(side.durationSeconds);
    if (dur !== "00:00") meta.push(dur);
    return el("div", { class: "cmp-take", children: [
      el("p", { class: "kicker mb-1", text: meta.join(" · ") }),
      el("p", { class: "font-600 truncate", text: side.title, attrs: { title: side.title } }),
      el("p", { class: "text-fog text-sm mt-1.5", text: verdict }),
    ] });
  }

  function render(model) {
    clear();
    host = el("section", {
      class: "reveal studio-compare pt-8 pb-8",
      attrs: { id: "studio-compare", "data-block": "compare", "aria-label": "Compare takes" },
    });
    state = { model: model, audios: { a: buildAudio(model, "a"), b: buildAudio(model, "b") }, activeKey: "b" };

    var closeBtn = el("button", {
      class: "btn-ghost rounded-lg px-3 h-8 text-xs shrink-0",
      text: "Close compare",
      attrs: { type: "button" },
      on: { click: function () { if (model.onClose) model.onClose(); } },
    });

    host.appendChild(el("div", { class: "flex items-center justify-between mb-5 gap-3", children: [
      el("div", { children: [
        el("p", { class: "kicker mb-1", text: "Compare · A / B" }),
        el("p", { class: "text-fog text-sm", text: "Hear the same moment in each take, then read the headline deltas." }),
      ] }),
      closeBtn,
    ] }));
    host.appendChild(transport(model));
    host.appendChild(el("div", { class: "cmp-takes grid grid-cols-1 sm:grid-cols-2 gap-4 mt-6", children: [
      takeCard(model, "a"),
      takeCard(model, "b"),
    ] }));
    host.appendChild(el("div", { class: "cmp-deltas mt-7", children: [
      el("p", { class: "kicker mb-3", text: "Headline deltas" }),
      deltaTable(model),
    ] }));
    // The audio elements live in the DOM (hidden) so they're inspectable and
    // torn down with the section.
    host.appendChild(el("div", { class: "sr-only", attrs: { "aria-hidden": "true" }, style: "display:none", children: [
      state.audios.a, state.audios.b,
    ] }));

    var main = document.getElementById("dashboard-main");
    if (main) main.insertBefore(host, main.firstChild);
    syncSwitchButtons();
    updateTransport();
    return host;
  }

  window.VocalAnalyzerStudioCompare = {
    render: render,
    clear: clear,
    isActive: isActive,
    involves: involves,
  };
})();
