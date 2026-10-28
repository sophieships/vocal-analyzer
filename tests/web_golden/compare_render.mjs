// jsdom harness for the Studio A/B compare view (web/app/studio/compare.ts).
//
// Usage: node compare_render.mjs
// Renders the compare view directly (no full app boot) into a minimal DOM and
// asserts its additive structure + the A/B switcher wiring. Prints "OK" on
// success; throws (non-zero exit) on the first failed assertion.
//
// Unlike home_render.mjs this does not boot the shell — run under
// `node --import tsx --import ./worker-url.mjs`, it points the global window
// and document at a fresh jsdom window, requires compare.ts (and its
// compare-logic / studio-logic imports) and drives compare.render(model) with
// a canned model, so the render + switch logic is exercised without stubbing
// getSession / audio fetches.

import assert from "node:assert";
import { createRequire } from "node:module";
const require = createRequire(import.meta.url);
import { dirname, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

import { JSDOM, VirtualConsole } from "jsdom";

const HERE = dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = resolve(HERE, "..", "..");
const STATIC_DIR = resolve(REPO_ROOT, "src/vocal_analyzer/web/static");

const virtualConsole = new VirtualConsole();
let sawError = false;
virtualConsole.on("jsdomError", (err) => { sawError = true; process.stderr.write(`[jsdom] ${err.message}\n`); });
virtualConsole.on("error", (...a) => { sawError = true; process.stderr.write(`[console.error] ${a.map(String).join(" ")}\n`); });

const dom = new JSDOM(
  '<!doctype html><html><body><main id="dashboard-main"><section id="detail-pane"></section></main></body></html>',
  {
    url: pathToFileURL(STATIC_DIR).href,
    runScripts: "dangerously",
    pretendToBeVisual: true,
    virtualConsole,
  },
);
const { window } = dom;
window.requestAnimationFrame = (cb) => { cb(0); return 0; };
// Every canvas call and style assignment, in order, so a test can read what was painted.
const canvasCalls = [];
window.HTMLCanvasElement.prototype.getContext = function () {
  return new Proxy({}, {
    get: (_t, name) => (...args) => { canvasCalls.push([name, args]); },
    set: (_t, name, value) => { canvasCalls.push(["=" + name, [value]]); return true; },
  });
};
window.HTMLCanvasElement.prototype.getBoundingClientRect = function () {
  return { width: 720, height: 252, left: 0, right: 720, top: 0, bottom: 252 };
};
// jsdom leaves HTMLMediaElement play/pause/load unimplemented (they log a
// noisy "Not implemented" jsdomError). Stub them so the switcher's pause/play
// calls are deterministic no-ops and don't trip the error guard.
window.HTMLMediaElement.prototype.play = function () { return Promise.resolve(); };
window.HTMLMediaElement.prototype.pause = function () {};
window.HTMLMediaElement.prototype.load = function () {};

Object.assign(globalThis, {window, document: window.document, getComputedStyle: window.getComputedStyle.bind(window)});
const {compare: Compare} = require(resolve(REPO_ROOT, 'web/app/studio/compare.ts'));
assert.ok(Compare && typeof Compare.render === "function", "compare module attached");

function metrics(pitchClass, resClass) {
  return [
    { key: "f0", classification: pitchClass, value: 140 },
    { key: "formant_dispersion", classification: resClass, value: 1100 },
  ];
}

const model = {
  a: {
    id: "sess-a", title: "Tuesday glide", dateLabel: "Jun 24", durationSeconds: 30,
    headlines: { f0: 140, formant_dispersion: 1100, pitch_expressiveness: 2.5 },
    metrics: metrics("masculine", "androgynous"), hasAudio: true, audioUrl: "/api/v1/sessions/sess-a/audio",
    timeline: {
      duration: 30,
      pitch_contour: [[0, 140], [10, 150], [20, null], [30, 160]],
      formant_tracks: [[0, 500, 1500, 2700], [15, 520, 1520, 2720], [30, 540, 1540, 2740]],
    },
    ranges: {
      pitch: { masculine: { low: 90, high: 155 }, androgynous: { low: 140, high: 180 }, feminine: { low: 165, high: 255 } },
      formant_dispersion: { masculine: { low: 850, high: 1200 }, androgynous: { low: 1050, high: 1300 }, feminine: { low: 1175, high: 1600 } },
    },
  },
  b: {
    id: "sess-b", title: "Today glide", dateLabel: "Jul 4", durationSeconds: 31,
    headlines: { f0: 160, formant_dispersion: 1090, pitch_expressiveness: 3.5 },
    metrics: metrics("androgynous", "androgynous"), hasAudio: true, audioUrl: "/api/v1/sessions/sess-b/audio",
    timeline: {
      duration: 31,
      pitch_contour: [[0, 150], [10, 170], [20, 180], [31, 165]],
      formant_tracks: [[0, 500, 1500, 2800], [15, 520, 1520, 2820], [31, 540, 1540, 2840]],
    },
    ranges: {
      pitch: { masculine: { low: 90, high: 155 }, androgynous: { low: 140, high: 180 }, feminine: { low: 165, high: 255 } },
      formant_dispersion: { masculine: { low: 850, high: 1200 }, androgynous: { low: 1050, high: 1300 }, feminine: { low: 1175, high: 1600 } },
    },
  },
  targets: {
    pitch: { low: 165, high: 255 }, resonance: { low: 1175, high: 1600 }, expressiveness: { low: 3, high: 6 },
  },
  onClose() { model._closed = true; },
};

Compare.render(model);
assert.strictEqual(sawError, false, "render produced no console/jsdom error");
assert.strictEqual(Compare.isActive(), true, "compare reports active after render");

const doc = window.document;
// Additive DOM: inserted into #dashboard-main, single #studio-compare section.
const section = doc.getElementById("studio-compare");
assert.ok(section, "#studio-compare section mounted");
assert.strictEqual(section.parentElement.id, "dashboard-main", "mounted inside the Studio main column");
assert.strictEqual(doc.querySelectorAll("#studio-compare").length, 1, "exactly one compare section");
assert.ok(doc.getElementById("detail-pane").isConnected, "the single-session detail pane is left in place");
assert.strictEqual(doc.getElementById("dashboard-main").firstElementChild, section, "compare mounts above the detail pane");

// Two audio elements, one per take.
const audios = section.querySelectorAll("audio");
assert.strictEqual(audios.length, 2, "two audio elements (A + B)");
assert.strictEqual(audios[0].getAttribute("src"), "/api/v1/sessions/sess-a/audio");
assert.strictEqual(audios[1].getAttribute("src"), "/api/v1/sessions/sess-b/audio");

// Headline delta table: one row per shared metric (3), each with A/B + Δ cells.
const rows = section.querySelectorAll(".cmp-table tbody tr");
assert.strictEqual(rows.length, 3, "three headline delta rows");
const firstDelta = rows[0].querySelector("td:last-child");
assert.strictEqual(firstDelta.textContent, "+20 Hz", "pitch delta B-A rendered");
assert.ok(firstDelta.classList.contains("delta-up"), "pitch climbed toward band -> mint (delta-up)");
// Dispersion eased farther below the band -> away -> amber.
assert.ok(rows[1].querySelector("td:last-child").classList.contains("text-amber"),
  "dispersion moved away from band -> amber");

// Both takes' verdict lines render (studio-logic.verdictText).
const takes = section.querySelectorAll(".cmp-take");
assert.strictEqual(takes.length, 2, "two take cards");
assert.ok(/pitch/i.test(takes[0].textContent), "take A carries a verdict line");

// Timeline overlay is lazy, accessible, and uses the shared math + palette.
const overlayButton = section.querySelector('[aria-controls="cmp-overlay-panel"]');
const overlayPanel = section.querySelector("#cmp-overlay-panel");
const overlayCanvas = section.querySelector("#cmp-overlay-canvas");
assert.ok(overlayButton && overlayPanel && overlayCanvas, "overlay control, panel, and canvas render");
assert.strictEqual(overlayButton.getAttribute("aria-expanded"), "false", "overlay starts collapsed");
assert.strictEqual(overlayPanel.hidden, true, "collapsed panel is hidden");
const paints = () => canvasCalls.filter(([name]) => name === "setTransform").length;
overlayButton.click();
assert.strictEqual(overlayButton.getAttribute("aria-expanded"), "true", "toggle expands overlay");
assert.strictEqual(overlayButton.hasAttribute("aria-pressed"), false,
  "disclosure button carries aria-expanded only (no doubled toggle semantics)");
assert.strictEqual(overlayPanel.hidden, false, "expanded panel is visible");
const paintsOnOpen = paints();
assert.ok(paintsOnOpen >= 1, "opening the overlay paints the canvas");
// Each lane draws both takes in its own hue: the older take (A) at the
// --chart-older-take-alpha of .45, the newer (B) solid (the dark tokens: no stylesheet here).
const strokes = new Set(canvasCalls.filter(([name]) => name === "=strokeStyle").map(([, [value]]) => value));
for (const colour of ["rgba(114,201,236,0.45)", "#72c9ec", "rgba(229,192,98,0.45)", "#e5c062"]) {
  assert.ok(strokes.has(colour), `the overlay strokes ${colour}; it stroked ${[...strokes].join(", ")}`);
}
assert.ok(/Pitch target: 165–255 Hz/.test(overlayPanel.textContent), "current pitch target is labeled");
assert.ok(/Resonance target: 1175–1600 Hz/.test(overlayPanel.textContent), "current resonance target is labeled");
window.dispatchEvent(new window.Event("va-theme-change"));
assert.ok(paints() > paintsOnOpen, "a theme change repaints the canvas");
overlayButton.click();
assert.strictEqual(overlayPanel.hidden, true, "second toggle collapses overlay");

// A/B switcher: B active on open; switching takes seeks the other take to the
// same position fraction and resumes playback only if the current take was
// playing. jsdom media elements report no duration, so each take's playback
// state is set on the element directly.
function mediaState(audio, { duration, currentTime, paused }) {
  Object.defineProperty(audio, "duration", { configurable: true, value: duration });
  Object.defineProperty(audio, "currentTime", { configurable: true, writable: true, value: currentTime });
  Object.defineProperty(audio, "paused", { configurable: true, writable: true, value: paused });
  audio.plays = 0;
  audio.play = function () { this.plays += 1; this.paused = false; return Promise.resolve(); };
  audio.pause = function () { this.paused = true; };
}
const switchBtns = section.querySelectorAll(".seg button");
assert.strictEqual(switchBtns.length, 2, "two switch buttons");
assert.strictEqual(switchBtns[1].getAttribute("aria-pressed"), "true", "B active on open");
assert.strictEqual(switchBtns[0].getAttribute("aria-pressed"), "false");
mediaState(audios[0], { duration: 30, currentTime: 0, paused: true });
mediaState(audios[1], { duration: 31, currentTime: 15.5, paused: false });
switchBtns[0].click();
assert.strictEqual(switchBtns[0].getAttribute("aria-pressed"), "true", "switch to A flips active");
assert.strictEqual(switchBtns[1].getAttribute("aria-pressed"), "false");
assert.strictEqual(audios[0].currentTime, 15, "A seeks to B's position fraction (half way)");
assert.strictEqual(audios[1].paused, true, "the take switched away from pauses");
assert.strictEqual(audios[0].plays, 1, "switching from a playing take resumes on the other");
audios[0].pause();
audios[0].currentTime = 7.5;
switchBtns[1].click();
assert.strictEqual(audios[1].currentTime, 7.75, "B seeks to A's position fraction (a quarter)");
assert.strictEqual(audios[1].plays, 0, "switching from a paused take does not start playback");

// involves() answers the delete-half bookkeeping; clear() removes the section.
assert.strictEqual(Compare.involves("sess-a"), true);
assert.strictEqual(Compare.involves("sess-zzz"), false);
Compare.clear();
assert.strictEqual(doc.getElementById("studio-compare"), null, "clear() removes the section");
assert.strictEqual(Compare.isActive(), false, "clear() marks inactive");

assert.strictEqual(sawError, false, "no console/jsdom error across the whole run");
process.stdout.write("OK\n");
