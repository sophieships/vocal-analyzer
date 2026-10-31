// jsdom cases for every state of the Studio library at #recordings (STUDIO.md, Library;
// SYSTEM-STATES.md §2 and §4), driven through the booted shell against the fake server of
// studio_app_harness.mjs with the page clock fixed at Wednesday 14 Oct 2026, 12:00 UTC:
// loading, empty, list error, rows in week groups with their captions and pitch values, the
// Latest link, search and its no-match state, the filter, Compare's two picks, a row's
// upload and analysis states, a failure out of view, and an offline delete.
// A finished batch's summary is in studio_app_upload.mjs; the undo bar in studio_app_delete.mjs.
//
// Usage: node studio_library_states.mjs <case>   (prints "OK" on success)

process.env.TZ = "UTC";

import assert from "node:assert";

import { exitOnUnhandledRejection } from "./app-shell.mjs";
import { jsonResponse } from "./boot-fetch.mjs";
import { FakeServer, boot, drain, libRow, openSessions, rowAction, runCase, setHash } from "./studio_app_harness.mjs";
import { summary } from "./studio_app_fixture.mjs";

exitOnUnhandledRejection();

const NOW = Date.UTC(2026, 9, 14, 12);
const at = (server, hash = "recordings") => boot(server, {}, hash, { now: NOW });

const library = (doc) => doc.getElementById("studio-library");
const text = (node) => (node ? node.textContent : null);
const visible = (node) => {
  for (let at = node; at && at.nodeType === 1; at = at.parentElement) if (at.hidden) return false;
  return true;
};
const buttonNamed = (doc, label) => [...library(doc).querySelectorAll("button")].find((b) => b.textContent === label && visible(b));
const headings = (doc) => [...library(doc).querySelectorAll(".va-week__heading")].map((h) => h.textContent);
const rowNames = (doc) => [...library(doc).querySelectorAll(".va-row")].map((r) => text(r.querySelector(".va-row__name")));
const noticeTitles = (doc) => [...library(doc).querySelectorAll(".va-library__notices .va-notice__title")].map(text);

// Four recordings across this week, last week, September and last December.
const FOUR = {
  items: [
    { ...summary("s1", "2026-10-13T09:00:00Z"), label: "Harbour reading", duration_seconds: 24, headlines: { f0: 186.4 } },
    { ...summary("s2", "2026-10-07T09:00:00Z"), filename: "reading-week-6.wav", duration_seconds: 65, headlines: { f0: 150 } },
    { ...summary("s3", "2026-09-20T09:00:00Z"), label: "A very long label that names the room, the microphone and the hour of the take", headlines: {} },
    { ...summary("s4", "2025-12-30T09:00:00Z"), filename: "realtime-session.wav", headlines: { f0: 201.6 } },
  ],
};

// While the first list request runs, three skeleton rows stand in and say what is loading.
async function loading() {
  const server = new FakeServer(FOUR);
  let answer;
  const gate = new Promise((r) => { answer = r; });
  server.handlers.push(async (method, path) => {
    if (method === "GET" && path === "/api/v1/sessions") await gate;
    return undefined;
  });
  const { doc } = await at(server);
  const skeleton = library(doc).querySelector(".va-skeleton");
  assert.strictEqual(skeleton.getAttribute("role"), "status");
  assert.strictEqual(text(skeleton), "Loading your recordings", "the skeleton says what is loading");
  assert.strictEqual(skeleton.querySelectorAll(".va-skeleton__row").length, 3);
  assert.deepStrictEqual(rowNames(doc), []);
  assert.strictEqual(text(library(doc).querySelector(".va-library__title")), "Recordings");
  answer();
  await drain();
  assert.strictEqual(library(doc).querySelector(".va-skeleton"), null, "the rows replace the skeleton");
  assert.strictEqual(rowNames(doc).length, 4);
}

// An empty library is one Empty state with its single Upload action; the header's Add
// recording, the search and the filters wait for the first row.
async function empty() {
  const { doc } = await at(new FakeServer({ items: [] }));
  const state = library(doc).querySelector(".va-empty");
  assert.strictEqual(text(state.querySelector(".va-empty__title")), "No recordings yet");
  assert.strictEqual(text(state.querySelector(".va-empty__body")),
    "Add a recording to see its pitch, resonance and expressiveness against your bands.");
  const actions = [...library(doc).querySelectorAll("button")].filter(visible).map(text);
  assert.deepStrictEqual(actions, ["Upload a recording"], "the empty library has one action");
  assert.ok(!visible(library(doc).querySelector(".va-search")), "no search without rows");
}

// A failed first load is an error Notice with Try again, never the empty state; Try again
// loads the list.
async function listError() {
  const server = new FakeServer(new Error("network down"));
  const { doc } = await at(server);
  assert.deepStrictEqual(noticeTitles(doc), ["The library didn't load"]);
  assert.strictEqual(text(library(doc).querySelector(".va-notice__caption")), "Your recordings are still saved.");
  assert.strictEqual(library(doc).querySelector(".va-empty"), null, "a failed load is not an empty library");
  server.library = FOUR;
  buttonNamed(doc, "Try again").click();
  await drain();
  assert.deepStrictEqual(noticeTitles(doc), [], "the notice leaves once the list loads");
  assert.strictEqual(rowNames(doc).length, 4);
}

// Rows sit under ISO-week headings that start on Monday, newest first, then one heading per
// older month; each row reads its date and length, and its median pitch over an inline scale.
// The Latest link opens the newest recording.
async function rowsAndWeeks() {
  const { doc } = await at(new FakeServer(FOUR));
  assert.deepStrictEqual(headings(doc), [
    "This week 12–18 Oct", "Last week 5–11 Oct", "Earlier September", "Earlier December 2025",
  ]);
  assert.deepStrictEqual(rowNames(doc), [
    "Harbour reading", "reading-week-6",
    "A very long label that names the room, the microphone and the hour of the take", "Live session",
  ]);
  const captions = [...library(doc).querySelectorAll(".va-row__caption")].map(text);
  assert.deepStrictEqual(captions, ["13 Oct, 0:24", "7 Oct, 1:05", "20 Sep, 0:30", "30 Dec 2025, 0:30"]);
  const row = libRow(doc, "s1");
  assert.strictEqual(text(row.querySelector(".va-row__num")), "186 Hz");
  assert.ok(row.querySelector(".va-row__value .va-band-scale"), "the value has its inline scale");
  assert.strictEqual(libRow(doc, "s3").querySelector(".va-row__value"), null, "no pitch, no value");
  assert.strictEqual(row.querySelector(".va-row__end").getAttribute("aria-label"), "More actions for Harbour reading");
  const latest = library(doc).querySelector(".va-library__latest");
  assert.strictEqual(latest.getAttribute("href"), "#recordings/s1");
  assert.strictEqual(text(latest), "Latest: Harbour reading, 13 Oct");
}

// #recordings alone opens no reading; a row opens #recordings/<id> and Back returns to the library.
async function routing() {
  const server = new FakeServer(FOUR);
  const { window, doc } = await at(server);
  assert.strictEqual(server.calls.filter((c) => /^\/api\/v1\/sessions\/s\d$/.test(c.path)).length, 0, "#recordings loads no reading");
  assert.strictEqual(doc.getElementById("dashboard").dataset.studioPage, "library");
  libRow(doc, "s2").querySelector(".va-row__main").click();
  await drain();
  assert.strictEqual(window.location.hash, "#recordings/s2");
  assert.strictEqual(doc.getElementById("dashboard").dataset.studioPage, "report");
  assert.deepStrictEqual(openSessions(doc), ["s2"]);
  window.history.back();
  await drain();
  assert.strictEqual(window.location.hash, "#recordings");
  assert.strictEqual(doc.getElementById("dashboard").dataset.studioPage, "library");
  assert.strictEqual(doc.activeElement, libRow(doc, "s2").querySelector(".va-row__main"), "focus returns to the opened row");
}

// Search matches names (labels and filenames) in any case; no match says so with Clear.
async function search() {
  const { window, doc } = await at(new FakeServer(FOUR));
  const input = library(doc).querySelector(".va-search__input");
  assert.strictEqual(input.getAttribute("placeholder"), "Search names");
  const type = async (value) => {
    input.value = value;
    input.dispatchEvent(new window.Event("input", { bubbles: true }));
    await drain(2);
  };
  await type("READING");
  assert.deepStrictEqual(rowNames(doc), ["Harbour reading", "reading-week-6"]);
  assert.deepStrictEqual(headings(doc), ["This week 12–18 Oct", "Last week 5–11 Oct"], "empty weeks drop out");
  await type("piano");
  assert.strictEqual(text(library(doc).querySelector(".va-library__none p")), "No recordings match “piano”.");
  buttonNamed(doc, "Clear").click();
  await drain(2);
  assert.strictEqual(input.value, "");
  assert.strictEqual(doc.activeElement, input, "Clear returns focus to the search");
  assert.strictEqual(rowNames(doc).length, 4);
}

// The filter splits takes Practice saved from other recordings; a practice row says so.
async function filter() {
  const server = new FakeServer(FOUR);
  const { window, doc } = await at(server);
  const M = window.vaTestModules;
  M.installApplication({ ...M.application, listPracticeRecords: async () => ({ items: [{ session_id: "s2" }], deleted_ids: [] }) });
  await setHash(window, "settings");
  await setHash(window, "recordings");
  const segment = (label) => [...library(doc).querySelectorAll(".va-seg__btn")].find((b) => b.textContent === label);
  assert.deepStrictEqual([...library(doc).querySelectorAll(".va-seg__btn")].map(text), ["All", "Recordings", "Practice"]);
  assert.strictEqual(segment("All").getAttribute("aria-pressed"), "true");
  assert.strictEqual(text(libRow(doc, "s2").querySelector(".va-row__caption")), "7 Oct, 1:05, practice take");
  segment("Practice").click();
  await drain(2);
  assert.deepStrictEqual(rowNames(doc), ["reading-week-6"]);
  assert.strictEqual(segment("Practice").getAttribute("aria-pressed"), "true");
  segment("Recordings").click();
  await drain(2);
  assert.deepStrictEqual(rowNames(doc), [
    "Harbour reading", "A very long label that names the room, the microphone and the hour of the take", "Live session",
  ]);
  M.installApplication({ ...M.application, listPracticeRecords: async () => ({ items: [], deleted_ids: [] }) });
  await setHash(window, "settings");
  await setHash(window, "recordings");
  segment("Practice").click();
  await drain(2);
  assert.strictEqual(text(library(doc).querySelector(".va-library__none p")), "No practice takes yet.");
}

// Compare turns rows into picks; two picks name the pair, older first, and Compare these opens
// the compare view. Cancel leaves pick mode with nothing opened.
async function comparePicks() {
  const { window, doc } = await at(new FakeServer(FOUR));
  const compare = buttonNamed(doc, "Compare");
  compare.click();
  await drain(2);
  assert.strictEqual(compare.getAttribute("aria-pressed"), "true");
  const bar = library(doc).querySelector(".va-library__pick");
  assert.strictEqual(text(bar.querySelector(".va-library__pick-text")), "Pick two recordings to compare.");
  assert.ok(buttonNamed(doc, "Compare these").disabled);
  const main = (id) => libRow(doc, id).querySelector(".va-row__main");
  assert.strictEqual(main("s1").getAttribute("aria-label"), "Pick Harbour reading");
  main("s1").click();
  await drain(2);
  main("s2").click();
  await drain(2);
  assert.strictEqual(main("s1").getAttribute("aria-pressed"), "true");
  assert.deepStrictEqual([text(main("s1").querySelector(".va-row__pick")), text(main("s2").querySelector(".va-row__pick"))], ["1", "2"]);
  assert.strictEqual(text(bar.querySelector(".va-library__pick-text")), "Compare 7 Oct and 13 Oct");
  assert.strictEqual(window.location.hash, "#recordings", "picking opens nothing");
  buttonNamed(doc, "Compare these").click();
  await drain();
  assert.strictEqual(window.location.hash, "#recordings/s2/vs/s1");
  assert.ok(doc.getElementById("studio-compare"), "the compare view opens");

  await setHash(window, "recordings");
  buttonNamed(doc, "Compare").click();
  await drain(2);
  buttonNamed(doc, "Cancel").click();
  await drain(2);
  assert.ok(!visible(library(doc).querySelector(".va-library__pick")), "Cancel leaves pick mode");
  assert.strictEqual(main("s1").hasAttribute("aria-pressed"), false);
}

// Files dropped on Studio are rows at the top of This week: Uploading until the server takes
// the file, Queued behind the files ahead of it until the analyzer reports, then Analyzing in
// the analyzer's words with the percentage it reports.
async function uploadRows() {
  const server = new FakeServer(FOUR);
  let take;
  const gate = new Promise((r) => { take = r; });
  server.handlers.push(async (method, path, init) => {
    if (method === "POST" && path === "/api/v1/jobs") {
      await gate;
      return jsonResponse({ job_id: init.body.get("file").name.replace(".wav", "") });
    }
    return undefined;
  });
  const { window, doc, sources } = await at(server);
  const files = ["a.wav", "b.wav"].map((name) => new window.File(["RIFF"], name, { type: "audio/wav" }));
  const drop = new window.Event("drop", { bubbles: true, cancelable: true });
  Object.defineProperty(drop, "dataTransfer", { value: { files } });
  doc.dispatchEvent(drop);
  await drain();
  const jobRow = (id) => library(doc).querySelector(`.va-row[data-job-id="${id}"]`);
  const states = () => [...library(doc).querySelectorAll(".va-row[data-job-id]")].map((r) => [
    text(r.querySelector(".va-row__name")), text(r.querySelector(".va-row__caption")), text(r.querySelector(".va-row__pct")),
  ]);
  assert.deepStrictEqual(states(), [["a", "Uploading", null], ["b", "Uploading", null]]);
  assert.strictEqual(headings(doc)[0], "This week 12–18 Oct");
  take();
  await drain();
  assert.deepStrictEqual(states(), [["a", "Queued", null], ["b", "QueuedWaits for 1 other", null]]);
  sources[0].emit("progress", JSON.stringify({ phase: "analyzing", fraction: 0.2, message: "Measuring resonance", filename: "a.wav" }));
  await drain(2);
  assert.deepStrictEqual(states()[0], ["a", "Measuring resonance", "20 %"]);
  const row = jobRow("a");
  const bar = row.querySelector(".va-row__progress");
  sources[0].emit("progress", JSON.stringify({ phase: "analyzing", fraction: 0.64, message: "Measuring pitch", filename: "a.wav" }));
  await drain(2);
  assert.deepStrictEqual(states()[0], ["a", "Measuring pitch", "64 %"]);
  assert.strictEqual(jobRow("a").querySelector(".va-row__bar > i").getAttribute("style"), "width:64%");
  assert.ok(row.isConnected && !bar.isConnected, "the progress slot is replaced, the row is kept");
  assert.strictEqual(jobRow("a").querySelector("button"), null, "the installed build offers no Cancel");
}

// A batch's summary reports its failed file; Try again runs it alone, and when it fails again
// while its row is out of view an error Notice names the file. Show it focuses the row's Try
// again, and the row itself carries the reason.
async function failureOutOfView() {
  const server = new FakeServer(FOUR);
  server.handlers.push(async (method, path, init) => {
    if (method === "POST" && path === "/api/v1/jobs") return jsonResponse({ job_id: init.body.get("file").name.replace(".wav", "") });
    if (method === "POST" && path === "/api/v1/jobs/b/analyze") return jsonResponse({ job_id: "b" }, 202);
    return undefined;
  });
  const { window, doc, sources } = await at(server);
  const files = ["a.wav", "b.wav"].map((name) => new window.File(["RIFF"], name, { type: "audio/wav" }));
  const drop = new window.Event("drop", { bubbles: true, cancelable: true });
  Object.defineProperty(drop, "dataTransfer", { value: { files } });
  doc.dispatchEvent(drop);
  await drain();
  const source = (id) => sources.filter((s) => s.url === `/api/v1/jobs/${id}/events`).at(-1);
  source("a").emit("done", JSON.stringify({ job_id: "a" }));
  source("b").emit("error", JSON.stringify({ code: "ANALYSIS_FAILED", message: "Analysis failed" }));
  await drain();
  assert.deepStrictEqual(noticeTitles(doc), ["1 of 2 analyzed. 1 couldn't finish."], "the batch's failure is in its summary only");
  buttonNamed(doc, "Try again").click();
  await drain();
  source("b").emit("error", JSON.stringify({ code: "ANALYSIS_FAILED", message: "The file seems cut short" }));
  await drain();
  // jsdom has no layout, so every row reads as out of view.
  assert.deepStrictEqual(noticeTitles(doc), ["Couldn't finish b"]);
  const failed = library(doc).querySelector('.va-row[data-errored-id="b"]');
  assert.strictEqual(text(failed.querySelector(".va-chip")), "Couldn't finish");
  assert.strictEqual(text(failed.querySelector(".va-row__reason")), "The file seems cut short");
  buttonNamed(doc, "Show it").click();
  await drain(2);
  assert.strictEqual(doc.activeElement, failed.querySelector(".va-row__retry"));
  assert.deepStrictEqual(noticeTitles(doc), [], "Show it closes the notice");
}

// Offline the installed build cannot reach its server, so ⋯ shows Delete disabled with the
// reason, and choosing it sends nothing.
async function offlineDelete() {
  const server = new FakeServer(FOUR);
  const { window, doc } = await at(server);
  Object.defineProperty(window.navigator, "onLine", { value: false, configurable: true });
  libRow(doc, "s2").querySelector(".va-row__end").click();
  const item = doc.querySelector('[role="dialog"] .va-menu-item');
  assert.strictEqual(item.textContent, "Delete recordingneeds the server");
  assert.strictEqual(item.disabled, true);
  item.click();
  await drain();
  assert.ok(libRow(doc, "s2"), "the row stays");
  assert.strictEqual(server.count("DELETE", "/api/v1/sessions/s2"), 0);
}

runCase({
  loading,
  empty,
  "list-error": listError,
  "rows-and-weeks": rowsAndWeeks,
  routing,
  search,
  filter,
  "compare-picks": comparePicks,
  "upload-rows": uploadRows,
  "failure-out-of-view": failureOutOfView,
  "offline-delete": offlineDelete,
}, process.argv[2]);
