// jsdom harness for the Studio phrase cards (web/app/studio/phrase-consistency.ts).
//
// Usage: node phrase_render.mjs
// Renders the cards directly (no full app boot) into a minimal DOM with a
// transcript card, and asserts the insertion before the transcript, each card's
// wording and fill width, and the no-band / no-transcript degrade paths.
// Prints "OK" on success; throws (non-zero exit) on the first failure.

import assert from "node:assert";
import { dirname, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

import { JSDOM, VirtualConsole } from "jsdom";

import { bundleModule } from "./module-entry.mjs";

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

const script = window.document.createElement("script");
script.textContent = (await bundleModule("web/app/studio/phrase-consistency.ts", "phraseModule")).toString();
window.document.body.appendChild(script);

const Cards = window.phraseModule;
assert.ok(Cards && typeof Cards.render === "function", "phrase cards module attached");
const doc = window.document;

const band = { pitch: { low: 165, high: 255 } };
// Two phrases split by a >1s gap: the first drifts below (140 at "going"), the
// second stays in band.
const contour = [
  [0.00, 200], [0.01, 200], [0.02, 150], [0.03, 140],
  [2.00, 200], [2.01, 210],
];
const words = [{ text: "going", start: 0.02, end: 0.05 }];

Cards.render({ timeline: { pitch_contour: contour, word_segments: words }, targets: band });
assert.strictEqual(sawError, false, "render produced no error");

const card = doc.getElementById("phrase-consistency-card");
assert.ok(card, "the cards mount");
// Inserted just before the transcript card .
assert.strictEqual(card.nextElementSibling && card.nextElementSibling.id, "transcript-card",
  "card sits immediately before the transcript");

// Each card: the title, the share inside, a bar filled to that share, and the note. Phrase 1
// has two of its four 10 ms frames in the band (50 %) and its furthest excursion, 140 Hz at
// 0.03 s, falls in "going"; phrase 2 has both frames in the band.
const cards = () => [...doc.querySelectorAll("#phrase-consistency-card .va-phrase")].map((li) => ({
  title: li.querySelector(".va-phrase__title").textContent,
  share: li.querySelector(".va-phrase__share").textContent,
  fill: li.querySelector(".va-phrase__fill").style.width,
  note: li.querySelector(".va-phrase__note").textContent,
}));
assert.deepStrictEqual(cards(), [
  { title: "Phrase 1, 0:00–0:00", share: "50 % inside", fill: "50%", note: 'Dipped under your band at "going".' },
  { title: "Phrase 2, 0:02–0:02", share: "100 % inside", fill: "100%", note: "Stayed inside your band." },
]);

// Re-render is idempotent: exactly one card, not two.
Cards.render({ timeline: { pitch_contour: contour, word_segments: words }, targets: band });
assert.strictEqual(doc.querySelectorAll("#phrase-consistency-card").length, 1, "re-render replaces, not appends");

// Degrade: no transcript words -> the cards still render, the note gives the time.
Cards.render({ timeline: { pitch_contour: contour }, targets: band });
const degraded = doc.getElementById("phrase-consistency-card");
assert.ok(degraded, "the cards still render without a transcript");
assert.strictEqual(cards()[0].note, "Dipped under your band at 0:00.", "without words the note gives the time");

// Over the band: one of two frames at 300 Hz.
Cards.render({ timeline: { pitch_contour: [[0, 200], [0.01, 300]] }, targets: band });
assert.deepStrictEqual(cards(), [
  { title: "Phrase 1, 0:00–0:00", share: "50 % inside", fill: "50%", note: "Rose over your band at 0:00." },
]);

// No band -> nothing to judge; the card is cleared.
Cards.render({ timeline: { pitch_contour: contour }, targets: {} });
assert.strictEqual(doc.getElementById("phrase-consistency-card"), null, "no band -> card removed");

process.stdout.write("OK\n");
