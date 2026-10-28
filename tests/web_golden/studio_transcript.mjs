// jsdom harness for the reading's transcript (web/app/studio/transcript.ts). Each case renders
// a transcript into a fresh window and reports the paragraph's pieces in order;
// tests/test_web/test_studio_transcript_dom.py asserts on the printed JSON.

import { dirname, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

import { JSDOM } from "jsdom";

import { bundleModule } from "./module-entry.mjs";

const HERE = dirname(fileURLToPath(import.meta.url));
const STATIC_DIR = resolve(HERE, "..", "..", "src/vocal_analyzer/web/static");
const bundle = (await bundleModule({ contents:
  "export {SyncTranscript} from './web/app/studio/transcript';" }, "transcriptModule")).toString();

function render(transcript, before = null) {
  const dom = new JSDOM('<!doctype html><html><body><section id="card" hidden></section></body></html>',
    { url: pathToFileURL(STATIC_DIR).href, runScripts: "dangerously", pretendToBeVisual: true });
  const script = dom.window.document.createElement("script");
  script.textContent = bundle;
  dom.window.document.body.appendChild(script);
  const card = dom.window.document.getElementById("card");
  const view = new dom.window.transcriptModule.SyncTranscript(card);
  if (before) view.setData(before);
  view.setData(transcript);
  const spans = [...card.querySelectorAll(".va-transcript__text > span")];
  const pieces = spans.map((span) => ({ kind: span.className, text: span.textContent }));
  const seeks = [];
  view.onSeek((time) => seeks.push(time));
  for (const span of spans) span.click();
  return { hidden: card.hidden, pieces, seeks };
}

const take = { full_text: "", model_name: "small", vowel_formants: [] };
const cases = {
  wordsAndGaps() {
    return render({ ...take,
      segments: [
        { text: "Hello", start: 1.0, end: 1.4 },
        { text: "Moon.", start: 124.92, end: 126.32 },
      ],
      non_speech_spans: [
        { start: 83.79, end: 99.31 },
        { start: 30.42, end: 47.98 },
        { start: 330.0, end: 335.2 },
      ],
    });
  },
  onlyGaps() {
    return render({ ...take, segments: [], non_speech_spans: [{ start: 30.42, end: 47.98 }] });
  },
  emptiedAfterWords() {
    const words = { ...take, segments: [{ text: "Hello", start: 1.0, end: 1.4 }] };
    return render({ ...take, segments: [], non_speech_spans: [] }, words);
  },
  noTranscript() {
    return render(null, { ...take, segments: [{ text: "Hello", start: 1.0, end: 1.4 }] });
  },
  storedBeforeGaps() {
    return render({ ...take, segments: [{ text: "Hello", start: 1.0, end: 1.4 }] });
  },
};

const out = {};
for (const [name, run] of Object.entries(cases)) out[name] = run();
process.stdout.write(JSON.stringify(out));
