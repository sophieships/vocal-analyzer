// jsdom cases for what the Studio shows while it works and when something fails: an upload
// followed through its job events, a failed job with Try again and Delete, the open reading's
// states (loading, a missing id, offline, a failed load, re-analysis and the URL it leaves), driven through the
// booted shell. studio_runtime_consent.mjs has the question before the analyzer downloads.
//
// Usage: node studio_app_states.mjs <case>   (prints "OK" on success)

import assert from "node:assert";

import { exitOnUnhandledRejection } from "./app-shell.mjs";
import { defaultBootBodies, jsonResponse } from "./boot-fetch.mjs";
import { RESULT, sessionPayload, summary } from "./studio_app_fixture.mjs";
import {
  FakeServer, TWO, boot, chooseFile, drain, hidden, libraryPage, notices, openSessions, operationError, runCase,
  setHash, undoBar, libraryOrder, libRow
} from "./studio_app_harness.mjs";

exitOnUnhandledRejection();


// An upload sends the saved analysis settings with the file, follows the job's
// event stream through a transient drop, loads the finished result, reloads
// the library, and Re-analyze sends the same settings.
async function uploadFollowsJobEvents() {
  const server = new FakeServer(TWO);
  const settings = { pitch_floor: 90, pitch_ceiling: 400 };
  server.handlers.push(async (method, path) => {
    if (method === "GET" && path === "/api/v1/config") {
      return jsonResponse({ ...defaultBootBodies().config, analysis_settings: settings });
    }
    if (method === "POST" && path === "/api/v1/jobs") return jsonResponse({ job_id: "up1" });
    if (method === "GET" && path === "/api/v1/sessions/up1") {
      return jsonResponse({ ...sessionPayload("up1"), filename: "take.wav", has_audio: true });
    }
    if (method === "HEAD" && path === "/api/v1/sessions/up1/audio") return new Response(null, { status: 200 });
    if (method === "POST" && path === "/api/v1/sessions/up1/jobs") return jsonResponse({ job_id: "up2" });
    return undefined;
  });
  const { window, doc, sources } = await boot(server, {}, "progress");
  chooseFile(window, doc.getElementById("file-input"), "take.wav");
  await drain();
  assert.strictEqual(window.location.hash, "#recordings", "an upload opens Recordings");
  assert.deepStrictEqual(server.bodies("POST", "/api/v1/jobs"),
    [{ pitch_floor: "90", pitch_ceiling: "400", file: "take.wav" }]);
  assert.deepStrictEqual(sources.map((s) => s.url), ["/api/v1/jobs/up1/events"]);
  assert.deepStrictEqual(notices(doc), [["progress", "Analyzing take", "Waiting for the analyzer to start…", []]]);

  // The engine's phase and message never reach the screen.
  sources[0].emit("progress", JSON.stringify({
    phase: "analyzing", fraction: 0.7, message: "Extracting pitch, formants, HNR...", filename: "take.wav",
  }));
  await drain();
  assert.deepStrictEqual(notices(doc), [["progress", "Analyzing take", "Analyzing the recording…", []]]);

  sources[0].emit("error", undefined);
  await drain();
  assert.deepStrictEqual(notices(doc), [["progress", "Analyzing take", "Analyzing the recording…", []]]);
  assert.strictEqual(sources[0].closed, false, "a transient drop keeps the stream and its step");

  sources[0].emit("done", JSON.stringify({ job_id: "up1" }));
  await drain();
  assert.strictEqual(server.count("GET", "/api/v1/sessions/up1"), 1, "the finished recording opens");
  assert.strictEqual(window.location.hash, "#recordings/up1", "at its own address");
  assert.deepStrictEqual(notices(doc), [], "the notice goes once the reading opens");
  assert.strictEqual(doc.getElementById("reading-name").textContent, "take");

  doc.getElementById("reanalyze-btn").click();
  await drain();
  assert.deepStrictEqual(server.bodies("POST", "/api/v1/sessions/up1/jobs"),
    [{ pitch_floor: "90", pitch_ceiling: "400" }]);
  assert.strictEqual(sources.at(-1).url, "/api/v1/jobs/up2/events");
  assert.deepStrictEqual(notices(doc), [["progress", "Re-analyzing take", "Waiting for the analyzer to start…", []]],
    "a re-analysis is followed above the reading");
  assert.ok(!hidden(doc.getElementById("main-content")), "the reading stays while it is analyzed again");
  assert.strictEqual(doc.getElementById("reanalyze-btn").disabled, true, "Re-analyze waits for the running one");
}

// A failed analysis reads as a sentence instead of the server's message. Retry is offered for
// a retryable code and runs the job again; a recording that cannot be analyzed gets no Retry.
async function jobFailureStatus() {
  const server = new FakeServer(TWO);
  server.handlers.push(async (method, path) => {
    if (method === "POST" && path === "/api/v1/jobs") return jsonResponse({ job_id: "up1" });
    if (method === "POST" && path === "/api/v1/jobs/up1/analyze") return jsonResponse({ job_id: "up1" });
    return undefined;
  });
  const { window, doc, sources, expireUndo } = await boot(server);
  const press = (label) => [...doc.querySelectorAll("#studio-notices button")].find((b) => b.textContent === label).click();
  chooseFile(window, doc.getElementById("file-input"), "take.wav");
  await drain();
  sources[0].emit("error", JSON.stringify({ code: "job_not_complete", message: "Analysis failed: ValueError: bad" }));
  await drain();
  assert.deepStrictEqual(notices(doc), [["error", "Couldn't finish take",
    "The analysis failed. The recording is saved, so you can retry the analysis.", ["Try again", "Delete"]]],
    "a failed analysis names the take, the reason, Try again and Delete");
  assert.strictEqual(doc.activeElement.textContent, "Try again", "focus moves to Try again");

  press("Try again");
  await drain();
  assert.strictEqual(server.count("POST", "/api/v1/jobs/up1/analyze"), 1, "Try again runs the job again");
  assert.deepStrictEqual(sources.map((s) => s.url), ["/api/v1/jobs/up1/events", "/api/v1/jobs/up1/events"]);
  sources[1].emit("progress", JSON.stringify({ phase: "queued", fraction: 0, message: "queued", filename: "take.wav" }));
  await drain();
  assert.deepStrictEqual(notices(doc), [["progress", "Analyzing take", "Waiting for the analyzer to start…", []]],
    "progress replaces the failure");

  sources[1].emit("error", JSON.stringify({ code: "INVALID_AUDIO", message: "Recording is empty and cannot be analyzed." }));
  await drain();
  assert.deepStrictEqual(notices(doc), [["error", "Couldn't finish take",
    "This recording cannot be analyzed. It may be empty, silent, shorter than one second, or in a format the analyzer cannot read.",
    ["Delete"]]], "a recording that cannot be analyzed offers Delete only");
  press("Delete");
  await drain();
  assert.deepStrictEqual(notices(doc), [], "Delete clears the notice");
  assert.strictEqual(undoBar(doc).querySelector(".va-undo__text").textContent, "Deleted take", "Delete offers Undo");
  await expireUndo();
  assert.strictEqual(server.count("DELETE", "/api/v1/sessions/up1"), 1, "Delete removes the failed take");
}


// The upload's notices name the recording the way every surface does: the file name without
// its audio extension, keeping the dots inside it. A save that fails says so by that name.
async function uploadNoticesNameTheRecording() {
  const server = new FakeServer(TWO);
  let saves = 0;
  server.handlers.push(async (method, path) => {
    if (method !== "POST" || path !== "/api/v1/jobs") return undefined;
    saves += 1;
    return saves === 1 ? jsonResponse({ job_id: "up1" }) : operationError(500, "DATABASE_ERROR", "Database is locked");
  });
  const { window, doc } = await boot(server);
  chooseFile(window, doc.getElementById("file-input"), "2026.05.28.read_aloud.flac");
  await drain();
  assert.deepStrictEqual(notices(doc),
    [["progress", "Analyzing 2026.05.28.read_aloud", "Waiting for the analyzer to start…", []]]);

  chooseFile(window, doc.getElementById("file-input"), "evening take.m4a");
  await drain();
  assert.deepStrictEqual(notices(doc).map((n) => n[1]), ["Couldn't save evening take"],
    "a failed save names the recording without its extension");
}

// Opening a recording shows the skeleton until it loads; the reading then replaces it.
async function readingLoads() {
  const server = new FakeServer(TWO);
  server.hold("s1");
  const { window, doc } = await boot(server);
  await setHash(window, "recordings/s1");
  const skeleton = doc.querySelector("#dashboard-main .va-skeleton");
  assert.ok(skeleton, "the skeleton stands in while the reading loads");
  assert.strictEqual(skeleton.querySelector(".sr-only").textContent, "Loading s1");
  server.release("s1");
  await drain();
  assert.strictEqual(doc.querySelector("#dashboard-main .va-skeleton"), null, "the reading replaces the skeleton");
  assert.deepStrictEqual(openSessions(doc), ["s1"]);
  assert.deepStrictEqual(notices(doc), []);
}

// A link to a recording that is not saved is an Empty state with a way back to the library.
async function readingMissingId() {
  const server = new FakeServer(TWO);
  server.handlers.push(async (method, path) => (method === "GET" && path === "/api/v1/sessions/gone"
    ? operationError(404, "NOT_FOUND", "Session not found") : undefined));
  const { window, doc } = await boot(server);
  await setHash(window, "recordings/gone");
  const empty = doc.querySelector("#dashboard-main .va-empty");
  assert.strictEqual(empty.querySelector("h2").textContent, "This recording isn't in your library");
  assert.strictEqual(empty.querySelector(".va-empty__body").textContent, "Its link names a recording that isn't saved here.");
  assert.deepStrictEqual(notices(doc), [], "a missing id is not an error notice");
  assert.strictEqual(doc.activeElement.textContent, "Recordings", "focus moves to Recordings");
  doc.activeElement.click();
  await drain();
  assert.strictEqual(window.location.hash, "#recordings");
  assert.ok(libraryPage(doc), "Library returns to the library");
  assert.strictEqual(doc.querySelector("#dashboard-main .va-empty"), null);
}

// A load that fails says so with the reason and Try again; offline it says the reading opens
// when the connection is back.
async function readingLoadFails() {
  const server = new FakeServer(TWO);
  let answer = () => operationError(500, "DATABASE_ERROR", "Database is locked");
  server.handlers.push(async (method, path) => (method === "GET" && path === "/api/v1/sessions/s1" ? answer() : undefined));
  const { window, doc } = await boot(server);
  await setHash(window, "recordings/s1");
  assert.deepStrictEqual(notices(doc), [["error", "Couldn't open s1", "Database is locked", ["Try again"]]]);
  assert.strictEqual(doc.activeElement.textContent, "Try again", "focus moves to Try again");

  answer = () => { throw new window.TypeError("Failed to fetch"); };
  Object.defineProperty(window.navigator, "onLine", { configurable: true, get: () => false });
  doc.activeElement.click();
  await drain();
  assert.deepStrictEqual(notices(doc), [["offline", "You're offline", "s1 opens when the connection is back.", ["Try again"]]]);

  answer = () => undefined;
  Object.defineProperty(window.navigator, "onLine", { configurable: true, get: () => true });
  [...doc.querySelectorAll("#studio-notices button")].find((b) => b.textContent === "Try again").click();
  await drain();
  assert.deepStrictEqual(notices(doc), [], "the reading opens and the notice goes");
  assert.deepStrictEqual(openSessions(doc), ["s1"]);
  assert.strictEqual(server.count("GET", "/api/v1/sessions/s1"), 3);
}

// An entry saved without an analysis says so in its row; opened, it is an Empty state that
// offers Delete, which deletes behind the Undo bar.
async function readingWithoutAnalysis() {
  const april = { id: "a1", label: null, filename: "a1.wav", timestamp: "2026-04-10T10:00:00Z", has_audio: false };
  const server = new FakeServer({ items: [TWO.items[0], { ...april, headlines: {}, has_analysis: false }] });
  server.handlers.push(async (method, path) => (method === "GET" && path === "/api/v1/sessions/a1"
    ? jsonResponse({ ...april, result: null }) : undefined));
  const { window, doc } = await boot(server);
  assert.match(libRow(doc, "a1").querySelector(".va-row__caption").textContent, /^Apr 10(, 2026)?Older analysis$/);
  assert.strictEqual(libRow(doc, "a1").querySelector(".va-row__retry").getAttribute("aria-label"), "Re-analyze a1", "its row offers Re-analyze");
  await setHash(window, "recordings/a1");
  const empty = doc.querySelector("#dashboard-main .va-empty");
  assert.strictEqual(empty.querySelector("h2").textContent, "Saved by an older version");
  assert.strictEqual(empty.querySelector(".va-empty__body").textContent,
    "This entry's analysis was saved by an older version of Vocal Analyzer, and Studio can't show it. Its recording wasn't kept.");
  assert.deepStrictEqual(notices(doc), [], "an entry without an analysis is not an error notice");
  assert.strictEqual(doc.activeElement.textContent, "Delete recording", "focus moves to Delete recording");
  doc.activeElement.click();
  await drain();
  assert.strictEqual(window.location.hash, "#recordings");
  assert.ok(libraryPage(doc), "deleting it returns to the library");
  assert.strictEqual(doc.querySelector("#dashboard-main .va-empty"), null);
  assert.strictEqual(undoBar(doc).querySelector(".va-undo__text").textContent, "Deleted a1");
  assert.deepStrictEqual(libraryOrder(doc), ["s1", "Undo bar"], "the Undo bar stands in its row's place");
}

// Re-analyze saves a new recording, n1, in s1's place. When it finishes, the URL names n1 in
// place of s1 without a new history entry, n1's row is the open one, and a reload opens n1 (#1267).
async function rerunUrlFollowsTheNewRecording() {
  const server = new FakeServer(TWO);
  server.handlers.push(async (method, path) => {
    if (method === "POST" && path === "/api/v1/sessions/s1/jobs") return jsonResponse({ job_id: "n1" });
    if (method === "GET" && path === "/api/v1/sessions/s1") return jsonResponse({ ...sessionPayload("s1"), has_audio: true });
    if (method === "HEAD" && path === "/api/v1/sessions/s1/audio") return new Response(null, { status: 200 });
    return undefined;
  });
  const { window, doc, sources } = await boot(server);
  await setHash(window, "recordings/s1");
  assert.deepStrictEqual(openSessions(doc), ["s1"]);
  const entries = window.history.length;
  doc.getElementById("reanalyze-btn").click();

  await drain();
  assert.strictEqual(sources.at(-1).url, "/api/v1/jobs/n1/events");
  server.library = { items: [summary("n1", "2026-06-02T10:00:00Z"), TWO.items[1]] };
  sources.at(-1).emit("done", JSON.stringify({ job_id: "n1" }));
  await drain();
  assert.strictEqual(window.location.hash, "#recordings/n1", "the URL names the new recording");
  assert.strictEqual(window.history.length, entries, "in the replaced one's place");
  assert.deepStrictEqual(openSessions(doc), ["n1"]);
  assert.strictEqual(libRow(doc, "n1").querySelector(".va-row__main").getAttribute("aria-current"), "page");
  assert.strictEqual(libRow(doc, "s2").querySelector(".va-row__main").getAttribute("aria-current"), null);

  const reloaded = await boot(server, {}, window.location.hash.slice(1));
  assert.deepStrictEqual(openSessions(reloaded.doc), ["n1"], "a reload opens the new recording");
}

// An upload that finishes while the person opens a row leaves their row open, whichever answers
// first, and Re-analyze runs on the row they opened.
async function uploadDoneRacesARowPress() {
  for (const order of ["job answers last", "row answers last"]) {
    const server = new FakeServer(TWO);
    // The answer that comes last waits until the case releases it.
    let release = () => {};
    const held = new Promise((r) => { release = r; });
    const last = order === "job answers last" ? "/api/v1/sessions/up1" : "/api/v1/sessions/s1";
    server.handlers.push(async (method, path) => {
      if (method === "GET" && path === last) await held;
      if (method === "POST" && path === "/api/v1/jobs") return jsonResponse({ job_id: "up1" });
      if (method === "GET" && path === "/api/v1/sessions/s1") return jsonResponse({ ...sessionPayload("s1"), has_audio: true });
      if (method === "HEAD" && path === "/api/v1/sessions/s1/audio") return new Response(null, { status: 200 });
      if (method === "POST" && /^\/api\/v1\/sessions\/[^/]+\/jobs$/.test(path)) return jsonResponse({ job_id: "n1" });
      return undefined;
    });
    const { window, doc, sources } = await boot(server);
    chooseFile(window, doc.getElementById("file-input"), "take.wav");
    await drain();
    const pressRow = async () => { libRow(doc, "s1").querySelector(".va-row__main").click(); await drain(); };
    if (order === "job answers last") {
      sources[0].emit("done", JSON.stringify({ job_id: "up1" }));
      await drain();
      await pressRow();
      release();
      await drain();
    } else {
      await pressRow();
      sources[0].emit("done", JSON.stringify({ job_id: "up1" }));
      await drain();
      assert.notDeepStrictEqual(openSessions(doc), ["take"], `${order}: the upload does not open over the row being opened`);
      release();
      await drain();
    }
    assert.deepStrictEqual(openSessions(doc), ["s1"], `${order}: the row the person pressed stays open`);
    assert.strictEqual(window.location.hash, "#recordings/s1", order);
    doc.getElementById("reanalyze-btn").click();
    await drain();
    assert.strictEqual(server.count("POST", "/api/v1/sessions/s1/jobs"), 1, `${order}: Re-analyze runs on s1`);
    assert.strictEqual(server.count("POST", "/api/v1/sessions/up1/jobs"), 0, `${order}: and not on the upload`);
  }
}

// Opening an entry an older version saved after a reading closes that reading: only the Empty
// state shows, the reading's rows go with it, and Space plays nothing.
async function olderEntryAfterAReading() {
  const server = new FakeServer(TWO);
  server.handlers.push(async (method, path) => {
    if (method === "GET" && path === "/api/v1/sessions/s1") {
      return jsonResponse({ ...sessionPayload("s1"), has_audio: true, result: { ...RESULT,
        transcript: { full_text: "Hello moon", model_name: "small", vowel_formants: [],
          segments: [{ text: "Hello", start: 0, end: 0.15 }, { text: "moon", start: 0.2, end: 0.3 }] } } });
    }
    if (method === "HEAD" && path === "/api/v1/sessions/s1/audio") return new Response(null, { status: 200 });
    if (method === "GET" && path === "/api/v1/sessions/a1") {
      return jsonResponse({ id: "a1", label: null, filename: "a1.wav", timestamp: "2026-04-10T10:00:00Z", has_audio: false, result: null });
    }
    return undefined;
  });
  const { window, doc } = await boot(server);
  let plays = 0;
  const play = window.HTMLMediaElement.prototype.play;
  window.HTMLMediaElement.prototype.play = function () { plays += 1; return play.call(this); };
  await setHash(window, "recordings/s1");
  assert.ok(doc.querySelector("#transcript-card .va-trow"), "s1's reading shows its rows");
  await setHash(window, "recordings/a1");
  assert.strictEqual(doc.querySelector("#dashboard-main .va-empty h2").textContent, "Saved by an older version");
  assert.ok(hidden(doc.getElementById("main-content")), "s1's reading is gone");
  assert.strictEqual(doc.querySelectorAll("#transcript-card .va-trow").length, 0, "with its rows");
  doc.body.dispatchEvent(new window.KeyboardEvent("keydown", { code: "Space", bubbles: true }));
  await drain();
  assert.strictEqual(plays, 0, "Space plays nothing");
}

const CASES = {
  "upload-follows-job-events": uploadFollowsJobEvents,
  "job-failure-status": jobFailureStatus,
  "upload-notices-name-the-recording": uploadNoticesNameTheRecording,
  "reading-loads": readingLoads,
  "reading-missing-id": readingMissingId,
  "reading-load-fails": readingLoadFails,
  "reading-without-analysis": readingWithoutAnalysis,
  "rerun-url-follows-the-new-recording": rerunUrlFollowsTheNewRecording,
  "upload-done-races-a-row-press": uploadDoneRacesARowPress,
  "older-entry-after-a-reading": olderEntryAfterAReading,
};

runCase(CASES, process.argv[2]);
