// jsdom harness for the Studio A/B compare view (compare.js).
//
// Usage: node compare_render.mjs
// Renders the compare view directly (no full app boot) into a minimal DOM and
// asserts its additive structure + the A/B switcher wiring. Prints "OK" on
// success; throws (non-zero exit) on the first failed assertion.
//
// Unlike home_render.mjs this does not boot the shell — it injects the three
// pure/render modules (compare-logic, studio-logic, compare) as <script>
// elements into a fresh jsdom window (runScripts: "dangerously") and drives
// VocalAnalyzerStudioCompare.render(model) with a canned model, so the render
// + switch logic is exercised without stubbing getSession / audio fetches.
// Real-audio fraction preservation (jsdom media elements report no duration)
// is covered by browser verification + the static source test.

import assert from "node:assert";
import { readFileSync } from "node:fs";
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
  '<!doctype html><html><body><main id="dashboard-main"></main></body></html>',
  {
    url: pathToFileURL(STATIC_DIR).href,
    runScripts: "dangerously",
    pretendToBeVisual: true,
    virtualConsole,
  },
);
const { window } = dom;
window.requestAnimationFrame = (cb) => { cb(0); return 0; };
// jsdom leaves HTMLMediaElement play/pause/load unimplemented (they log a
// noisy "Not implemented" jsdomError). Stub them so the switcher's pause/play
// calls are deterministic no-ops and don't trip the error guard.
window.HTMLMediaElement.prototype.play = function () { return Promise.resolve(); };
window.HTMLMediaElement.prototype.pause = function () {};
window.HTMLMediaElement.prototype.load = function () {};

// Inject each module as a <script> so it runs in the window scope (attaching
// to window.*). Order matters: compare.js reads window.vaCompareLogic /
// vaStudioLogic at IIFE-eval time.
function loadModule(name) {
  const script = window.document.createElement("script");
  script.textContent = readFileSync(resolve(STATIC_DIR, name), "utf8");
  window.document.body.appendChild(script);
}
loadModule("dom-helpers.js");
loadModule("compare-logic.js");
loadModule("studio-logic.js");
loadModule("compare.js");

const Compare = window.VocalAnalyzerStudioCompare;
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
  },
  b: {
    id: "sess-b", title: "Today glide", dateLabel: "Jul 4", durationSeconds: 31,
    headlines: { f0: 160, formant_dispersion: 1090, pitch_expressiveness: 3.5 },
    metrics: metrics("androgynous", "androgynous"), hasAudio: true, audioUrl: "/api/v1/sessions/sess-b/audio",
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

// A/B switcher: B active on open; clicking Take A flips aria-pressed without
// erroring (fraction preservation is verified in a real browser).
const switchBtns = section.querySelectorAll(".seg button");
assert.strictEqual(switchBtns.length, 2, "two switch buttons");
assert.strictEqual(switchBtns[1].getAttribute("aria-pressed"), "true", "B active on open");
assert.strictEqual(switchBtns[0].getAttribute("aria-pressed"), "false");
switchBtns[0].click();
assert.strictEqual(switchBtns[0].getAttribute("aria-pressed"), "true", "switch to A flips active");
assert.strictEqual(switchBtns[1].getAttribute("aria-pressed"), "false");

// involves() answers the delete-half bookkeeping; clear() removes the section.
assert.strictEqual(Compare.involves("sess-a"), true);
assert.strictEqual(Compare.involves("sess-zzz"), false);
Compare.clear();
assert.strictEqual(doc.getElementById("studio-compare"), null, "clear() removes the section");
assert.strictEqual(Compare.isActive(), false, "clear() marks inactive");

assert.strictEqual(sawError, false, "no console/jsdom error across the whole run");
process.stdout.write("OK\n");
