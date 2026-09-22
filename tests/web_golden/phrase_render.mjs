// jsdom harness for the Studio phrase-consistency chips (phrase-consistency.js).
//
// Usage: node phrase_render.mjs
// Renders the chips directly (no full app boot) into a minimal DOM with a
// transcript card, and asserts the additive insertion, the drifted/in-band
// chip split, word naming, and the no-band / no-transcript degrade paths.
// Prints "OK" on success; throws (non-zero exit) on the first failure.

import assert from "node:assert";
import { buildSync } from "esbuild";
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
  '<!doctype html><html><body><main id="dashboard-main">'
    + '<div id="transcript-card"></div></main></body></html>',
  { url: pathToFileURL(STATIC_DIR).href, runScripts: "dangerously", pretendToBeVisual: true, virtualConsole },
);
const { window } = dom;

function loadModule(name) {
  const script = window.document.createElement("script");
  script.textContent = buildSync({ entryPoints: [resolve(REPO_ROOT, "web/app/studio", name)], bundle: true, format: "iife", globalName: "phraseModule", write: false }).outputFiles[0].text;
  window.document.body.appendChild(script);
}
loadModule("phrase-consistency.ts");

const Chips = window.phraseModule;
assert.ok(Chips && typeof Chips.render === "function", "phrase chips module attached");
const doc = window.document;

const band = { pitch: { low: 165, high: 255 } };
// Two phrases split by a >1s gap: the first drifts below (140 at "going"), the
// second stays in band.
const contour = [
  [0.00, 200], [0.01, 200], [0.02, 150], [0.03, 140],
  [2.00, 200], [2.01, 210],
];
const words = [{ text: "going", start: 0.02, end: 0.05 }];

Chips.render({ timeline: { pitch_contour: contour, word_segments: words }, targets: band });
assert.strictEqual(sawError, false, "render produced no error");

const card = doc.getElementById("phrase-consistency-card");
assert.ok(card, "chips card mounted");
// Inserted just before the transcript card (chips read "over the transcript").
assert.strictEqual(card.nextElementSibling && card.nextElementSibling.id, "transcript-card",
  "card sits immediately before the transcript");

const chips = card.querySelectorAll(".pc-chip");
assert.strictEqual(chips.length, 2, "one chip per phrase");
assert.ok(chips[0].classList.contains("drifted"), "phrase 1 drifted -> amber chip");
assert.ok(/going/.test(chips[0].textContent), "drifted chip names the word");
assert.ok(/below/.test(chips[0].textContent), "drifted chip states the direction");
assert.ok(!chips[1].classList.contains("drifted"), "phrase 2 stayed in band -> calm chip");

// Re-render is idempotent: exactly one card, not two.
Chips.render({ timeline: { pitch_contour: contour, word_segments: words }, targets: band });
assert.strictEqual(doc.querySelectorAll("#phrase-consistency-card").length, 1, "re-render replaces, not appends");

// Degrade: no transcript words -> chips still render, without a word name.
Chips.render({ timeline: { pitch_contour: contour }, targets: band });
const degraded = doc.getElementById("phrase-consistency-card");
assert.ok(degraded, "chips still render without a transcript");
assert.ok(!/going/.test(degraded.textContent), "no word name without a transcript");

// No band -> nothing to judge; the card is cleared.
Chips.render({ timeline: { pitch_contour: contour }, targets: {} });
assert.strictEqual(doc.getElementById("phrase-consistency-card"), null, "no band -> card removed");

process.stdout.write("OK\n");
