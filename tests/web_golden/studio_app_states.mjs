// jsdom cases for what the Studio shows while it works and when something fails: an upload
// followed through its job events, a failed job with Try again and Delete, the open reading's
// states (loading, a missing id, offline, a failed load, re-analysis), driven through the
// booted shell. studio_runtime_consent.mjs has the question before the analyzer downloads.
//
// Usage: node studio_app_states.mjs <case>   (prints "OK" on success)

import assert from "node:assert";

import { exitOnUnhandledRejection } from "./app-shell.mjs";
import { defaultBootBodies, jsonResponse } from "./boot-fetch.mjs";
import { RESULT } from "./studio_app_fixture.mjs";
import {
  FakeServer, TWO, boot, chooseFile, drain, hidden, libraryPage, notices, openSessions, operationError, runCase,
  setHash, undoBar, libraryOrder, libRow
} from "./studio_app_harness.mjs";

exitOnUnhandledRejection();


// An upload sends the saved analysis settings with the file, follows the job's
// event stream through a transient drop, loads the finished result, reloads
// Home's lists, and Re-analyze sends the same settings.
async function uploadFollowsJobEvents() {
  const server = new FakeServer(TWO);
  const settings = { pitch_floor: 90, pitch_ceiling: 400 };
  server.handlers.push(async (method, path) => {
    if (method === "GET" && path === "/api/v1/config") {
      return jsonResponse({ ...defaultBootBodies().config, analysis_settings: settings });
    }
    if (method === "POST" && path === "/api/v1/jobs") return jsonResponse({ job_id: "up1" });
    if (method === "GET" && path === "/api/v1/jobs/up1") {
      return jsonResponse({ id: "up1", status: "done", filename: "take.wav", result: RESULT });
    }
    if (method === "POST" && path === "/api/v1/sessions/up1/jobs") return jsonResponse({ job_id: "up2" });
    return undefined;
  });
  const { window, doc, sources } = await boot(server, {}, "home");
  const homeReloads = [];
  window.vaTestModules.home.reload = () => { homeReloads.push("reload"); };
  chooseFile(window, doc.getElementById("file-input"), "take.wav");
  await drain();
  assert.strictEqual(window.location.hash, "#studio", "an upload opens Studio");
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
  assert.deepStrictEqual(notices(doc), [["progress", "Analyzing take", "Connection interrupted. Reconnecting…", []]]);
  assert.strictEqual(sources[0].closed, false, "a transient drop keeps the stream");

  sources[0].emit("done", JSON.stringify({ job_id: "up1" }));
  await drain();
  assert.strictEqual(server.count("GET", "/api/v1/jobs/up1"), 1, "the finished job loads");
  assert.deepStrictEqual(notices(doc), [], "the notice goes once the reading opens");
  assert.strictEqual(doc.getElementById("transport-title").textContent, "take");
  assert.deepStrictEqual(homeReloads, ["reload"], "a finished analysis reloads Home's lists");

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
  await setHash(window, "studio/s1");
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
  await setHash(window, "studio/gone");
  const empty = doc.querySelector("#dashboard-main .va-empty");
  assert.strictEqual(empty.querySelector("h2").textContent, "This recording isn't in your library");
  assert.strictEqual(empty.querySelector(".va-empty__body").textContent, "Its link names a recording that isn't saved here.");
  assert.deepStrictEqual(notices(doc), [], "a missing id is not an error notice");
  assert.strictEqual(doc.activeElement.textContent, "Library", "focus moves to Library");
  doc.activeElement.click();
  await drain();
  assert.strictEqual(window.location.hash, "#studio");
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
  await setHash(window, "studio/s1");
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

// Deleting the open recording returns to the library with Undo, focus on the row in its place.
async function deleteOpenReading() {
  const server = new FakeServer(TWO);
  const { window, doc } = await boot(server);
  await setHash(window, "studio/s1");
  doc.querySelector('#studio-player [aria-label^="More for"]').click();
  await drain();
  const item = [...doc.querySelectorAll('[role="dialog"] .va-menu-item')].find((b) => b.textContent === "Delete recording");
  assert.ok(item, "the reading's More offers Delete recording");
  item.click();
  await drain();
  assert.strictEqual(window.location.hash, "#studio");
  assert.ok(libraryPage(doc), "deleting the open recording returns to the library");
  assert.strictEqual(undoBar(doc).querySelector(".va-undo__text").textContent, "Deleted s1");
  assert.deepStrictEqual(libraryOrder(doc), ["Undo bar", "s2"], "the Undo bar stands in its row's place");
  assert.strictEqual(doc.activeElement, undoBar(doc).querySelector("button"), "focus moves to Undo");
}

// An entry saved without an analysis says so in its row; opened, it is an Empty state that
// offers Delete, which deletes behind the Undo bar.
async function readingWithoutAnalysis() {
  const april = { id: "a1", label: null, filename: "a1.wav", timestamp: "2026-04-10T10:00:00Z", has_audio: false };
  const server = new FakeServer({ items: [TWO.items[0], { ...april, headlines: {}, has_analysis: false }] });
  server.handlers.push(async (method, path) => (method === "GET" && path === "/api/v1/sessions/a1"
    ? jsonResponse({ ...april, result: null }) : undefined));
  const { window, doc } = await boot(server);
  assert.match(libRow(doc, "a1").querySelector(".va-row__caption").textContent, /^10 Apr( 2026)?, older analysis, can't be shown$/);
  await setHash(window, "studio/a1");
  const empty = doc.querySelector("#dashboard-main .va-empty");
  assert.strictEqual(empty.querySelector("h2").textContent, "Saved by an older version");
  assert.strictEqual(empty.querySelector(".va-empty__body").textContent,
    "This entry's analysis was saved by an older version of Vocal Analyzer, and Studio can't show it. Its recording wasn't kept.");
  assert.deepStrictEqual(notices(doc), [], "an entry without an analysis is not an error notice");
  assert.strictEqual(doc.activeElement.textContent, "Delete recording", "focus moves to Delete recording");
  doc.activeElement.click();
  await drain();
  assert.strictEqual(window.location.hash, "#studio");
  assert.ok(libraryPage(doc), "deleting it returns to the library");
  assert.strictEqual(doc.querySelector("#dashboard-main .va-empty"), null);
  assert.strictEqual(undoBar(doc).querySelector(".va-undo__text").textContent, "Deleted a1");
  assert.deepStrictEqual(libraryOrder(doc), ["s1", "Undo bar"], "the Undo bar stands in its row's place");
}

const CASES = {
  "upload-follows-job-events": uploadFollowsJobEvents,
  "job-failure-status": jobFailureStatus,
  "upload-notices-name-the-recording": uploadNoticesNameTheRecording,
  "reading-loads": readingLoads,
  "reading-missing-id": readingMissingId,
  "reading-load-fails": readingLoadFails,
  "delete-open-reading": deleteOpenReading,
  "reading-without-analysis": readingWithoutAnalysis,
};

runCase(CASES, process.argv[2]);
