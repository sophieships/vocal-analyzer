// jsdom harness for editing the reading's words: the transcript rows (web/app/studio/transcript-rows.ts)
// driven by transcriptEdits (web/app/studio/transcript-edits.ts) with a fake store, re-analysis and
// runtime download question, whose answers are `runtime`, one per pencil tap.
// Each case mounts a fresh window and reports what the rows, the prompt and the fakes saw;
// tests/test_web/test_studio_transcript_edit_dom.py asserts on the printed JSON.

import { JSDOM } from "jsdom";

import { bundleModule } from "./module-entry.mjs";

const bundle = (await bundleModule({ contents:
  "export {TranscriptRows} from './web/app/studio/transcript-rows';"
  + "export {transcriptEdits} from './web/app/studio/transcript-edits';" }, "editModule")).toString();

const take = { full_text: "", model_name: "small", vowel_formants: [] };
// "Hi there" then a wordless stretch at 30–48 s, then "Moon."
const REPORT = {
  transcript: { ...take,
    segments: [{ text: "Hi", start: 1.0, end: 1.4 }, { text: "there", start: 1.5, end: 1.9 }, { text: "Moon.", start: 124.9, end: 126.3 }],
    non_speech_spans: [{ start: 30.42, end: 47.98 }],
  },
  timeline: { pitch_contour: [] },
  targets: {},
};
const WHISPER = REPORT.transcript.segments;
// What the store answers once "Hi" became "Hello": the timing rule kept the other words.
const STORED = {
  schema: 1, edited_at: "2026-10-31T09:00:00+00:00", consumed_by: null, whisper_words: WHISPER,
  words: [
    { text: "Hello", start: 1.0, end: 1.4, changed: true },
    { text: "there", start: 1.5, end: 1.9, changed: false },
    { text: "Moon.", start: 124.9, end: 126.3, changed: false },
  ],
};

function mount({ edited = null, runtime = [], putFails = false } = {}) {
  const dom = new JSDOM('<!doctype html><html><body><section id="card" hidden></section></body></html>',
    { url: "http://localhost/#recordings/s1", runScripts: "dangerously", pretendToBeVisual: true });
  const { window } = dom;
  const script = window.document.createElement("script");
  script.textContent = bundle;
  window.document.body.appendChild(script);
  const card = window.document.getElementById("card");
  const rows = new window.editModule.TranscriptRows(card);
  const seen = { puts: [], reruns: [], problems: [], asks: [], lanes: [] };
  // What the timeline's words lane is handed each time the rows render (playback.ts wires it).
  rows.onRows((shown) => seen.lanes.push(shown.flatMap((row) => row.words.map((word) => word.text)).join(" ")));
  const edits = window.editModule.transcriptEdits({
    rows,
    // The download question, before the prompt: true where the runtime is installed.
    runtimeAgreed: async () => {
      seen.asks.push(sheetTitle(window));
      return runtime.length ? runtime.shift() : true;
    },
    put: async (id, words) => {
      seen.puts.push({ id, words });
      if (putFails) throw new Error("Server unavailable");
      return STORED;
    },
    rerun: (id) => seen.reruns.push(id),
    problem: (title) => seen.problems.push(title),
  });
  edits.open("s1", edited);
  rows.setData(REPORT);
  return { window, card, edits, seen };
}

const settle = () => new Promise((done) => setTimeout(done, 0));
const press = (window, node, key) => node.dispatchEvent(new window.KeyboardEvent("keydown", { key, bubbles: true, cancelable: true }));
const pencils = (card) => [...card.querySelectorAll(".va-trow__edit")];
const sheetTitle = (window) => window.document.querySelector(".va-confirm .va-sheet__title")?.textContent ?? null;
function sheetButton(window, label) {
  return [...window.document.querySelectorAll(".va-confirm button")].find((b) => b.textContent === label);
}

function describe(card) {
  return {
    caption: card.querySelector(".va-caption")?.textContent ?? null,
    rows: [...card.querySelectorAll(".va-trow")].map((row) => ({
      text: row.querySelector(".va-trow__words")?.textContent ?? null,
      input: row.querySelector(".va-trow__input")?.value ?? null,
      was: row.querySelector(".va-trow__was")?.textContent ?? null,
      chip: row.querySelector(".va-chip")?.textContent ?? null,
      swap: row.querySelector(".va-trow__swap")?.textContent ?? null,
      pencil: row.querySelector(".va-trow__edit")?.getAttribute("aria-label") ?? null,
    })),
  };
}

// Opens row `index` and answers the prompt with `answer` when it shows.
async function openRow(window, card, index, answer = "Keep as text") {
  pencils(card)[index].click();
  await settle();
  const prompted = sheetTitle(window);
  if (prompted) sheetButton(window, answer).click();
  await settle();
  return prompted;
}

const cases = {
  async atRest() {
    const { card } = mount();
    return describe(card);
  },
  async runtimeDeclined() {
    // "Not now" on the download, then "Download and continue" on the next tap.
    const { window, card, seen } = mount({ runtime: [false, true] });
    const declined = await openRow(window, card, 0);
    const closed = { input: card.querySelector(".va-trow__input")?.value ?? null, pencils: pencils(card).length };
    const prompt = await openRow(window, card, 0);
    return { declined, closed, prompt, asks: seen.asks, puts: seen.puts.length, input: card.querySelector(".va-trow__input")?.value ?? null };
  },
  async editOpens() {
    const { window, card } = mount();
    const prompt = await openRow(window, card, 0);
    return { prompt, ...describe(card), focused: window.document.activeElement?.className ?? null };
  },
  async enterCommits() {
    const { window, card, seen } = mount();
    await openRow(window, card, 0);
    const input = card.querySelector(".va-trow__input");
    input.value = "Hello there";
    press(window, input, "Enter");
    await settle();
    return { puts: seen.puts, reruns: seen.reruns, lanes: [seen.lanes[0], seen.lanes.at(-1)], ...describe(card) };
  },
  async noWordsRowCommits() {
    const { window, card, seen } = mount();
    await openRow(window, card, 1);
    card.querySelector(".va-trow__input").value = "la la";
    press(window, card.querySelector(".va-trow__input"), "Enter");
    await settle();
    return { words: seen.puts[0].words };
  },
  async escapeRestores() {
    const { window, card, seen } = mount();
    await openRow(window, card, 0);
    const input = card.querySelector(".va-trow__input");
    input.value = "Goodbye";
    press(window, input, "Escape");
    await settle();
    return { puts: seen.puts.length, ...describe(card) };
  },
  async promptOnce() {
    const { window, card } = mount();
    const first = await openRow(window, card, 0);
    press(window, card.querySelector(".va-trow__input"), "Escape");
    const second = await openRow(window, card, 2);
    return { first, second };
  },
  async acceptedRerunsWhenLeaving() {
    const { window, card, seen, edits } = mount();
    await openRow(window, card, 0, "Re-analyze when I'm done");
    const input = card.querySelector(".va-trow__input");
    input.value = "Hello there";
    press(window, input, "Enter");
    await settle();
    const afterDone = [...seen.reruns];
    await openRow(window, card, 2);
    card.querySelector(".va-trow__input").value = "Moon!";
    press(window, card.querySelector(".va-trow__input"), "Enter");
    await settle();
    const afterSecondDone = [...seen.reruns];
    edits.leave();
    await settle();
    return { afterDone, afterSecondDone, puts: seen.puts.length, reruns: seen.reruns };
  },
  async acceptedThenCancelled() {
    const { window, card, seen, edits } = mount();
    await openRow(window, card, 0, "Re-analyze when I'm done");
    press(window, card.querySelector(".va-trow__input"), "Escape");
    edits.leave();
    await settle();
    return { reruns: seen.reruns };
  },
  async reanalyzeSettles() {
    const { window, card, seen, edits } = mount();
    await openRow(window, card, 0, "Re-analyze when I'm done");
    card.querySelector(".va-trow__input").value = "Hello there";
    const source = await edits.settle();
    edits.leave();
    await settle();
    return { source, puts: seen.puts.length, reruns: seen.reruns, pencils: pencils(card).length, ...describe(card) };
  },
  async reanalyzeFailedSave() {
    const { window, card, edits } = mount({ putFails: true });
    await openRow(window, card, 0);
    card.querySelector(".va-trow__input").value = "Hello there";
    return { source: await edits.settle(), input: card.querySelector(".va-trow__input")?.value ?? null };
  },
  async deletedWord() {
    // "there" deleted: no word is changed, and the row ends at "Hi".
    const { card } = mount({ edited: { ...STORED, words: [{ ...STORED.words[0], text: "Hi", changed: false }, STORED.words[2]] } });
    const before = describe(card);
    card.querySelector(".va-trow__swap").click();
    return { before, original: describe(card) };
  },
  async leavingMidEdit() {
    const { window, card, seen, edits } = mount();
    await openRow(window, card, 0, "Re-analyze when I'm done");
    card.querySelector(".va-trow__input").value = "Hello there";
    edits.leave();
    await settle();
    return { puts: seen.puts.length, reruns: seen.reruns };
  },
  async failedSaveKeepsRowOpen() {
    const { window, card, seen } = mount({ putFails: true });
    await openRow(window, card, 0);
    card.querySelector(".va-trow__input").value = "Hello there";
    press(window, card.querySelector(".va-trow__input"), "Enter");
    await settle();
    return { problems: seen.problems, ...describe(card) };
  },
  async storedEdit() {
    const { window, card } = mount({ edited: STORED });
    const before = describe(card);
    card.querySelector(".va-trow__swap").click();
    const original = describe(card);
    card.querySelector(".va-trow__swap").click();
    const back = describe(card);
    await openRow(window, card, 0);
    const editing = describe(card);
    [...card.querySelectorAll(".va-trow__editor button")].find((b) => b.textContent === "Restore original").click();
    return { before, original, back, editing, restored: card.querySelector(".va-trow__input").value };
  },
  async unchangedEdit() {
    const { card, edits } = mount({ edited: { ...STORED, words: STORED.words.map((w, i) => ({ ...w, text: WHISPER[i].text, changed: false })) } });
    return { chips: card.querySelectorAll(".va-chip").length, source: await edits.settle() };
  },
};

const out = {};
for (const [name, run] of Object.entries(cases)) out[name] = await run();
process.stdout.write(JSON.stringify(out));
