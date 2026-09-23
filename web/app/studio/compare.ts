import * as C from './compare-logic';
import * as L from './studio-logic';
import {el} from '../dom-helpers';
import {genderPrefs as G} from '../gender-prefs';
import {niceTicks} from './timeline-math';
import {TimelineRenderer as TR} from './timeline';
import type {Band, CompareModel} from './types';
type TakeKey = 'a' | 'b';
type OverlaySeries = ReturnType<typeof C.sampleOverlay>;
type OverlayGrid = NonNullable<OverlaySeries>['pitch'];
type OverlayPalette = typeof TR.TL;
interface CompareState {
  model: CompareModel; audios: Record<TakeKey, HTMLAudioElement>; activeKey: TakeKey;
  overlay?: CompareOverlay; playBtn?: HTMLButtonElement; timeEl?: HTMLElement; fillEl?: HTMLElement;
  switchBtns?: Partial<Record<TakeKey, HTMLButtonElement>>;
}
/*
 * Studio A/B compare view — the "make progress audible" surface.
 *
 * Additive DOM: this module owns a dedicated `#studio-compare` section it
 * inserts into the Studio main column on demand and removes on close. It never
 * touches the single-session detail pane (studio / timeline / transcript) —
 * studio/app.ts hides those panes while compare is active and restores them after, so
 * the golden DOM snapshot of the single-session render is unaffected.
 *
 * The view carries four things: an instant A/B playback switcher (two audio
 * elements, only one plays; switching preserves the position fraction so you
 * hear the same moment in each take), a headline delta table (pitch /
 * dispersion / expressiveness from each take's stored headlines, direction
 * band-relative via compare-logic.ts), an optional full-recording contour
 * overlay, and each take's verdict line.
 *
 * DOM is built with createElement/textContent/setAttribute (security hook);
 * the pure pairing + delta math lives in compare-logic.ts
 * and is node-tested without a DOM.
 */


  // Canonical element builder, shared across surfaces (dom-helpers.ts). Aliased
  // so the call sites below stay untouched.

  function fmt(value: number | null | undefined, digits?: number) {
    if (value == null || isNaN(value)) return "—";
    return Number(value).toFixed(digits == null ? 0 : digits);
  }

  function formatClock(seconds: number | null | undefined) {
    if (seconds == null || isNaN(seconds)) return "00:00";
    var m = Math.floor(seconds / 60);
    var s = Math.floor(seconds % 60);
    return String(m).padStart(2, "0") + ":" + String(s).padStart(2, "0");
  }

  // Module state: the mounted container + the active model, so isActive()/
  // involves() can answer studio/app.ts's delete + route bookkeeping.
  var host: HTMLElement | null = null;
  var state: CompareState | null = null; // { model, audios: {a, b}, activeKey, ... }

  function valuesFromGrid(grid: OverlayGrid | null | undefined) {
    return grid ? grid.values.filter((v): v is number => v != null && !isNaN(v)) : [];
  }

  function targetFor(model: CompareModel, key: string) {
    var band = model && model.targets && model.targets[key];
    return band && band.low != null && band.high != null ? band : null;
  }

  function boundsFor(model: CompareModel, laneKey: string, gridA: OverlayGrid | null | undefined, gridB: OverlayGrid | null | undefined, target: Band | null | undefined) {
    var rangeKey = laneKey === "pitch" ? "pitch" : "formant_dispersion";
    var vals = valuesFromGrid(gridA).concat(valuesFromGrid(gridB));
    // ranges is a server-wide constant (results_view.FRONTEND_RANGES), so one
    // side's copy covers both takes.
    var side = (model.a && model.a.ranges) || (model.b && model.b.ranges) || {};
    const range = laneKey === "pitch" ? side[rangeKey] : null;
    if (range) {
      (["masculine", "androgynous", "feminine"] as const).forEach(function (name) {
        var band = range[name];
        if (band && band.low != null) vals.push(Number(band.low));
        if (band && band.high != null) vals.push(Number(band.high));
      });
    }
    if (target) vals.push(Number(target.low), Number(target.high));
    if (!vals.length) return null;
    var lo = Math.min.apply(null, vals);
    var hi = Math.max.apply(null, vals);
    if (!(hi > lo)) { lo -= 1; hi += 1; }
    var pad = (hi - lo) * 0.08;
    return { low: lo - pad, high: hi + pad };
  }

  class CompareOverlay {
  canvas: HTMLCanvasElement;
  ctx: CanvasRenderingContext2D | null;
  model: CompareModel;
  height: number;
  plotX: number;
  width = 0;
  _resizePending: boolean;
  _destroyed: boolean;
  prepared: {a: ReturnType<typeof C.prepareOverlay>; b: ReturnType<typeof C.prepareOverlay>};
  _onWindowChange: () => void;
  constructor(canvas: HTMLCanvasElement, model: CompareModel) {
    this.canvas = canvas;
    this.ctx = canvas.getContext("2d");
    this.model = model;
    this.height = 252;
    this.plotX = 58;
    this._resizePending = false;
    this._destroyed = false;
    this.prepared = {
      a: C.prepareOverlay(model.a),
      b: C.prepareOverlay(model.b),
    };
    this._onWindowChange = this._scheduleDraw.bind(this);
    window.addEventListener("resize", this._onWindowChange);
    window.addEventListener("va-theme-change", this._onWindowChange);
  }

  destroy() {
    // No cancel bookkeeping: a frame already scheduled sees _destroyed and
    // no-ops (the single-session renderer handles teardown the same way).
    this._destroyed = true;
    this._resizePending = false;
    window.removeEventListener("resize", this._onWindowChange);
    window.removeEventListener("va-theme-change", this._onWindowChange);
  };

  _scheduleDraw() {
    if (this._destroyed || this._resizePending) return;
    this._resizePending = true;
    var self = this;
    var schedule = typeof window.requestAnimationFrame === "function"
      ? window.requestAnimationFrame.bind(window) : function (cb: FrameRequestCallback) { setTimeout(cb, 16); };
    schedule(function () {
      self._resizePending = false;
      if (!self._destroyed) self.draw();
    });
  };

  _stroke(grid: OverlayGrid | null | undefined, duration: number, scaleY: (value: number) => number, color: string) {
    if (!grid || !grid.values || !(duration > 0)) return;
    const ctx = this.ctx;
    if (!ctx) return;
    var plotW = this.width - this.plotX;
    ctx.strokeStyle = color;
    ctx.lineWidth = 2;
    ctx.lineJoin = "round";
    ctx.lineCap = "round";
    ctx.beginPath();
    var penDown = false;
    for (var i = 0; i < grid.values.length; i++) {
      var value = grid.values[i];
      if (value == null) { penDown = false; continue; }
      var fraction = Math.min(1, (i * grid.step + grid.step / 2) / duration);
      var x = this.plotX + fraction * plotW;
      var y = scaleY(value);
      if (penDown) ctx.lineTo(x, y);
      else { ctx.moveTo(x, y); penDown = true; }
    }
    ctx.stroke();
  };

  _lane(lane: {key: "pitch" | "dispersion"; y: number; h: number; label: string}, seriesA: OverlaySeries, seriesB: OverlaySeries, target: Band | null | undefined, palette: OverlayPalette) {
    const ctx = this.ctx;
    if (!ctx) return;
    const bounds = boundsFor(this.model, lane.key, seriesA && seriesA[lane.key], seriesB && seriesB[lane.key], target);
    if (!bounds) return;
    var self = this;
    var scaleY = function (value: number) {
      return lane.y + lane.h - ((value - bounds.low) / (bounds.high - bounds.low)) * lane.h;
    };

    if (target) {
      var top = scaleY(target.high);
      var bottom = scaleY(target.low);
      ctx.fillStyle = palette.band;
      ctx.fillRect(this.plotX, top, this.width - this.plotX, bottom - top);
      ctx.strokeStyle = palette.bandEdge;
      ctx.setLineDash([3, 4]);
      ctx.beginPath();
      ctx.moveTo(this.plotX, top); ctx.lineTo(this.width, top);
      ctx.moveTo(this.plotX, bottom); ctx.lineTo(this.width, bottom);
      ctx.stroke();
      ctx.setLineDash([]);
      ctx.fillStyle = palette.bandText;
      ctx.font = "9px 'Martian Mono', Menlo, monospace";
      ctx.textAlign = "right";
      ctx.textBaseline = "top";
      ctx.fillText("TARGET " + fmt(target.low) + "–" + fmt(target.high) + " Hz", this.width - 8, top + 4);
    }

    var ticks = niceTicks(bounds.low, bounds.high, 3);
    ctx.font = "9px 'Martian Mono', Menlo, monospace";
    ctx.textAlign = "right";
    ctx.textBaseline = "middle";
    ticks.forEach(function (tick) {
      var y = scaleY(tick);
      ctx.strokeStyle = palette.grid;
      ctx.lineWidth = 0.5;
      ctx.beginPath(); ctx.moveTo(self.plotX, y); ctx.lineTo(self.width, y); ctx.stroke();
      ctx.fillStyle = palette.axisText;
      ctx.fillText(String(tick), self.plotX - 8, y);
    });

    ctx.fillStyle = palette.laneLabel;
    ctx.font = "600 10px 'Martian Mono', Menlo, monospace";
    ctx.textAlign = "left";
    ctx.textBaseline = "bottom";
    ctx.fillText(lane.label, this.plotX, lane.y - 7);
    if (seriesA) this._stroke(seriesA[lane.key], seriesA.duration, scaleY, palette.takeA);
    if (seriesB) this._stroke(seriesB[lane.key], seriesB.duration, scaleY, palette.takeB);
  };

  draw() {
    if (!this.ctx || !this.canvas || this.canvas.hidden) return;
    var rect = this.canvas.getBoundingClientRect();
    var width = Math.max(280, Math.round(rect.width || this.canvas.clientWidth || 720));
    var dpr = window.devicePixelRatio || 1;
    this.width = width;
    this.canvas.width = width * dpr;
    this.canvas.height = this.height * dpr;
    this.canvas.style.height = this.height + "px";
    this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    if (TR && typeof TR.refreshPalette === "function") TR.refreshPalette();
    var palette = TR && TR.TL;
    if (!palette) return;
    this.ctx.fillStyle = palette.bg;
    this.ctx.fillRect(0, 0, width, this.height);

    var plotWidth = width - this.plotX;
    var seriesA = C.sampleOverlay(this.prepared.a, plotWidth);
    var seriesB = C.sampleOverlay(this.prepared.b, plotWidth);
    this._lane(
      { key: "pitch", y: 32, h: 78, label: "PITCH · Hz" }, seriesA, seriesB,
      targetFor(this.model, "pitch"), palette
    );
    this._lane(
      { key: "dispersion", y: 148, h: 78, label: "RESONANCE · F1–F3 spacing (Hz)" },
      seriesA, seriesB, null, palette
    );
  };

  }

  function teardownAudio() {
    if (!state || !state.audios) return;
    (["a", "b"] as const).forEach(function (key) {
      var au = state!.audios[key];
      if (!au) return;
      try { au.pause(); } catch (_e) { /* already gone */ }
      au.src = "";
    });
  }

export function clear() {
    if (state && state.overlay) state.overlay.destroy();
    teardownAudio();
    if (host && host.parentNode) host.parentNode.removeChild(host);
    host = null;
    state = null;
  }

export function isActive() { return !!state; }

export function involves(sessionId: string) {
    if (!state || !state.model) return false;
    return state.model.a.id === sessionId || state.model.b.id === sessionId;
  }

  // ── one row of the headline delta table ─────────────────────────────────────
  function deltaCell(value: number | null | undefined, digits?: number) {
    return el("td", { class: "cmp-num mono", text: value == null ? "—" : fmt(value, digits) });
  }

  function deltaBadge(row: ReturnType<typeof C.headlineDeltas>[number]) {
    if (row.methodMismatch) return el("td", { class: "cmp-num text-fog2", text: "Method changed" });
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

  function deltaTable(model: CompareModel) {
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

  function setPlayIcon(playing: boolean) {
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
  function switchTo(key: TakeKey) {
    if (!state || key === state!.activeKey) return;
    var cur = activeAudio();
    var next = state!.audios[key];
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
    (["a", "b"] as const).forEach(function (key) {
      var btn = state!.switchBtns![key];
      if (!btn) return;
      var on = key === state!.activeKey;
      btn.classList.toggle("on", on);
      btn.setAttribute("aria-pressed", on ? "true" : "false");
    });
  }

  function buildAudio(model: CompareModel, key: TakeKey) {
    var side = model[key];
    var au = document.createElement("audio");
    au.preload = "metadata";
    au.setAttribute("data-compare-audio", key);
    if (side.hasAudio && side.audioUrl) au.src = side.audioUrl;
    au.addEventListener("timeupdate", function () { if (state && key === state!.activeKey) updateTransport(); });
    au.addEventListener("loadedmetadata", function () { if (state && key === state!.activeKey) updateTransport(); });
    au.addEventListener("ended", function () { if (state && key === state!.activeKey) setPlayIcon(false); });
    return au;
  }

  function transport(model: CompareModel) {
    var switchBtns: Partial<Record<TakeKey, HTMLButtonElement>> = {};
    function switchButton(key: TakeKey, label: string) {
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
    state!.playBtn = playBtn;
    state!.timeEl = timeEl;
    state!.fillEl = fillEl;
    state!.switchBtns = switchBtns;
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

  function takeCard(model: CompareModel, key: TakeKey) {
    var side = model[key];
    var coding = G && G.effective ? G.effective("studio") : true;
    var verdict = L ? L.verdictText(side.metrics || [], coding) : "";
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

  function targetLabel(label: string, band: Band | null | undefined) {
    return label + ": " + (band ? fmt(band.low) + "–" + fmt(band.high) + " Hz" : "not set");
  }

  function overlayControl(model: CompareModel) {
    var canvas = el("canvas", {
      class: "cmp-overlay-canvas w-full",
      attrs: {
        id: "cmp-overlay-canvas",
        role: "img",
        "aria-label": "Take A and Take B pitch and resonance contours over normalized recording progress",
      },
    });
    canvas.hidden = true;
    var panel = el("div", {
      class: "cmp-overlay-panel mt-4",
      attrs: { id: "cmp-overlay-panel" },
      children: [
        el("div", { class: "cmp-overlay-legend flex flex-wrap items-center gap-x-5 gap-y-2 mb-3", children: [
          el("span", { class: "cmp-legend-item text-xs", children: [el("i", { class: "take-a" }), document.createTextNode("Take A")] }),
          el("span", { class: "cmp-legend-item text-xs", children: [el("i", { class: "take-b" }), document.createTextNode("Take B")] }),
          el("span", { class: "cmp-target-note text-xs text-fog", text: "Shaded bands = current targets" }),
        ] }),
        canvas,
        el("div", { class: "cmp-target-labels flex flex-wrap gap-x-5 gap-y-1 mt-2 text-xs text-fog2", children: [
          el("span", { text: targetLabel("Pitch target", targetFor(model, "pitch")) }),
          el("span", { text: targetLabel("Resonance target", targetFor(model, "resonance")) }),
          el("span", { text: "Horizontal axis: recording progress (0–100%)" }),
        ] }),
      ],
    });
    panel.hidden = true;
    var button = el("button", {
      class: "btn-ghost rounded-lg px-3 h-9 text-xs",
      text: "Show contour overlay",
      attrs: {
        // A disclosure button: aria-expanded alone carries the state (the
        // ARIA disclosure pattern does not combine it with aria-pressed —
        // screen readers would announce the same state twice).
        type: "button", "aria-controls": "cmp-overlay-panel", "aria-expanded": "false",
      },
      on: { click: function () {
        var opening = panel.hidden;
        panel.hidden = !opening;
        canvas.hidden = !opening;
        button.setAttribute("aria-expanded", opening ? "true" : "false");
        button.textContent = opening ? "Hide contour overlay" : "Show contour overlay";
        if (opening && state) {
          if (!state.overlay) state.overlay = new CompareOverlay(canvas, model);
          state.overlay.draw();
        }
      } },
    });
    return el("div", { class: "cmp-overlay mt-7", children: [
      el("div", { class: "flex items-center justify-between gap-3", children: [
        el("div", { children: [
          el("p", { class: "kicker mb-1", text: "Timeline overlay" }),
          el("p", { class: "text-fog text-sm", text: "Compare both takes at the same relative moment." }),
        ] }),
        button,
      ] }),
      panel,
    ] });
  }

export function render(model: CompareModel) {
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
    var changedMethods = C.methodMismatches(model.a, model.b);
    if (changedMethods.length) {
      host.appendChild(el("p", { class: "text-fog text-sm", text: "Analysis method changed: " + changedMethods.join(", ") + ". Affected measurements are not directly comparable." }));
    }
    host.appendChild(overlayControl(model));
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

  {
    G.subscribe(function () {
      if (state) render(state.model);
    });
  }

  export const compare = {
    render: render,
    clear: clear,
    isActive: isActive,
    involves: involves,
  };
