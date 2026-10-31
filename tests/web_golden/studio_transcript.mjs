// jsdom harness for the reading's transcript rows (web/app/studio/transcript-rows.ts). Each case
// renders a report into a fresh window and reports the rows in order, what playback marks and
// what pressing seeks to; tests/test_web/test_studio_transcript_dom.py asserts on the printed JSON.

import { dirname, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

import { JSDOM } from "jsdom";

import { bundleModule } from "./module-entry.mjs";

const HERE = dirname(fileURLToPath(import.meta.url));
const STATIC_DIR = resolve(HERE, "..", "..", "src/vocal_analyzer/web/static");
const bundle = (await bundleModule({ contents:
  "export {TranscriptRows} from './web/app/studio/transcript-rows';" }, "transcriptModule")).toString();

function mount() {
  const dom = new JSDOM('<!doctype html><html><body><section id="card" hidden></section></body></html>',
    { url: pathToFileURL(STATIC_DIR).href, runScripts: "dangerously", pretendToBeVisual: true });
  const script = dom.window.document.createElement("script");
  script.textContent = bundle;
  dom.window.document.body.appendChild(script);
  const card = dom.window.document.getElementById("card");
  return { card, view: new dom.window.transcriptModule.TranscriptRows(card) };
}

function rowsOf(card) {
  return [...card.querySelectorAll(".va-trow")].map((row) => ({
    kind: row.dataset.kind,
    time: row.querySelector(".va-trow__time").textContent,
    share: row.querySelector(".va-trow__pct")?.textContent ?? null,
    fill: row.querySelector(".va-trow__fill")?.style.width ?? null,
    words: [...row.querySelectorAll(".va-trow__word")].map((w) => w.textContent + (w.classList.contains("is-outside") ? "*" : "")),
    text: row.querySelector(".va-trow__words").textContent,
  }));
}

function describe(card) {
  return {
    hidden: card.hidden,
    caption: card.querySelector(".va-caption")?.textContent ?? null,
    collapsed: card.querySelector(".va-transcript__rows")?.dataset.collapsed !== undefined,
    showAll: card.querySelector(".va-transcript__all")?.textContent ?? null,
    rows: rowsOf(card),
  };
}

const take = { full_text: "", model_name: "small", vowel_formants: [] };
const band = { pitch: { low: 165, high: 255 } };
// Two phrases 1.5 s apart, with a word that sat under the band, and a wordless stretch between.
const REPORT = {
  transcript: { ...take,
    segments: [
      { text: "Hello", start: 1.0, end: 1.4 },
      { text: "there,", start: 1.5, end: 1.9 },
      { text: "Moon.", start: 124.92, end: 126.32 },
    ],
    non_speech_spans: [{ start: 30.42, end: 47.98 }],
  },
  timeline: { pitch_contour: [[1.0, 200], [1.2, 200], [1.5, 150], [1.7, 140], [1.9, null], [125, 200], [126, 210]] },
  targets: band,
};

const cases = {
  rowsAndCaption() {
    const { card, view } = mount();
    view.setData(REPORT);
    return describe(card);
  },
  playback() {
    const { card, view } = mount();
    view.setData(REPORT);
    const marks = () => ({
      playing: [...card.querySelectorAll(".va-trow.is-playing .va-trow__time")].map((t) => t.textContent),
      current: [...card.querySelectorAll(".va-trow__word.is-current")].map((w) => w.textContent),
    });
    view.update(1.6);
    const during = marks();
    view.update(40);
    const silent = marks();
    view.update(200);
    const after = marks();
    return { during, silent, after };
  },
  seeks() {
    const { card, view } = mount();
    view.setData(REPORT);
    const seeks = [];
    view.onSeek((time) => seeks.push(time));
    card.querySelectorAll(".va-trow__time")[1].click();
    [...card.querySelectorAll(".va-trow__word")].find((w) => w.textContent === "Moon.").click();
    card.querySelector(".va-trow__words--none").click();
    return { seeks, label: card.querySelectorAll(".va-trow__time")[1].getAttribute("aria-label") };
  },
  withoutBand() {
    const { card, view } = mount();
    view.setData({ ...REPORT, targets: {} });
    return describe(card);
  },
  manyRows() {
    const { card, view } = mount();
    const segments = Array.from({ length: 9 }, (_, i) => ({ text: "w" + i, start: i * 3, end: i * 3 + 1 }));
    view.setData({ transcript: { ...take, segments }, timeline: { pitch_contour: [] }, targets: band });
    const before = describe(card);
    view.update(24.5);
    const afterPlayback = describe(card);
    return { before: { collapsed: before.collapsed, showAll: before.showAll, rows: before.rows.length },
      afterPlayback: { collapsed: afterPlayback.collapsed, showAll: afterPlayback.showAll } };
  },
  showAllPressed() {
    const { card, view } = mount();
    const segments = Array.from({ length: 7 }, (_, i) => ({ text: "w" + i, start: i * 3, end: i * 3 + 1 }));
    view.setData({ transcript: { ...take, segments }, timeline: {}, targets: {} });
    card.querySelector(".va-transcript__all").click();
    const after = describe(card);
    return { collapsed: after.collapsed, showAll: after.showAll };
  },
  onlyGaps() {
    const { card, view } = mount();
    view.setData({ transcript: { ...take, segments: [], non_speech_spans: [{ start: 30.42, end: 47.98 }] }, timeline: {}, targets: band });
    return describe(card);
  },
  emptiedAfterWords() {
    const { card, view } = mount();
    view.setData(REPORT);
    view.setData({ transcript: { ...take, segments: [], non_speech_spans: [] }, timeline: {}, targets: {} });
    return describe(card);
  },
  noTranscript() {
    const { card, view } = mount();
    view.setData(REPORT);
    view.setData({ timeline: REPORT.timeline, targets: band });
    return describe(card);
  },
};

const out = {};
for (const [name, run] of Object.entries(cases)) out[name] = run();
process.stdout.write(JSON.stringify(out));
