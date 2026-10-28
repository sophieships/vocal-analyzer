// jsdom cases for what the Studio shows while it works and when something fails: an upload
// followed through its job events, a failed job with Try again and Delete, the open reading's
// states (loading, a missing id, offline, a failed load, re-analysis) and the question before
// the analysis runtime downloads, driven through the booted shell.
//
// Usage: node studio_app_states.mjs <case>   (prints "OK" on success)

import { createRequire } from "node:module";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import assert from "node:assert";

import { exitOnUnhandledRejection } from "./app-shell.mjs";
import { defaultBootBodies, jsonResponse } from "./boot-fetch.mjs";
import { RESULT, sessionPayload } from "./studio_app_fixture.mjs";
import {
  FakeServer, TWO, boot, chooseFile, drain, hidden, libRow, libraryPage, notices, openSessions, operationError, runCase,
  setHash, undoBar, libraryOrder
} from "./studio_app_harness.mjs";

exitOnUnhandledRejection();

const require = createRequire(import.meta.url);
const HERE = dirname(fileURLToPath(import.meta.url));
const compareLogic = require(resolve(HERE, "..", "..", "web/app/studio/compare-logic.ts"));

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
  assert.deepStrictEqual(notices(doc), [["progress", "Analyzing take.wav", "Waiting for the analyzer to start…", []]]);

  // The engine's phase and message never reach the screen.
  sources[0].emit("progress", JSON.stringify({
    phase: "analyzing", fraction: 0.7, message: "Extracting pitch, formants, HNR...", filename: "take.wav",
  }));
  await drain();
  assert.deepStrictEqual(notices(doc), [["progress", "Analyzing take.wav", "Analyzing the recording…", []]]);

  sources[0].emit("error", undefined);
  await drain();
  assert.deepStrictEqual(notices(doc), [["progress", "Analyzing take.wav", "Connection interrupted. Reconnecting…", []]]);
  assert.strictEqual(sources[0].closed, false, "a transient drop keeps the stream");

  sources[0].emit("done", JSON.stringify({ job_id: "up1" }));
  await drain();
  assert.strictEqual(server.count("GET", "/api/v1/jobs/up1"), 1, "the finished job loads");
  assert.deepStrictEqual(notices(doc), [], "the notice goes once the reading opens");
  assert.strictEqual(doc.getElementById("transport-title").textContent, "take.wav");
  assert.deepStrictEqual(homeReloads, ["reload"], "a finished analysis reloads Home's lists");

  doc.getElementById("reanalyze-btn").click();
  await drain();
  assert.deepStrictEqual(server.bodies("POST", "/api/v1/sessions/up1/jobs"),
    [{ pitch_floor: "90", pitch_ceiling: "400" }]);
  assert.strictEqual(sources.at(-1).url, "/api/v1/jobs/up2/events");
  assert.deepStrictEqual(notices(doc), [["progress", "Re-analyzing take.wav", "Waiting for the analyzer to start…", []]],
    "a re-analysis is followed above the reading");
  assert.ok(!hidden(doc.getElementById("main-content")), "the reading stays while it is analyzed again");
  assert.strictEqual(doc.getElementById("reanalyze-btn").disabled, true, "Re-analyze waits for the running one");
}

// With the runtime not installed, an upload and a re-run ask before they
// download it. Not now changes nothing: the open report stays open and no job
// starts. Once the user agrees, the upload replaces the open report.
async function runtimeDownloadAsksFirst() {
  const server = new FakeServer(TWO);
  server.handlers.push(async (method, path) => {
    if (method === "POST" && path === "/api/v1/jobs") return jsonResponse({ job_id: "up1" });
    if (method === "GET" && path === "/api/v1/sessions/s1") return jsonResponse({ ...sessionPayload("s1"), has_audio: true });
    return undefined;
  });
  const { window, doc } = await boot(server);
  // The report opens before the runtime is missing: opening one asks too (reportAsksBeforeRuntimeDownload).
  await setHash(window, "studio/s1");
  window.vaTestModules.installDevice({ runtimeDownloadSize: async () => 22_400_000 });
  const notice = () => doc.querySelector('[aria-label="Analysis runtime download"]');
  const answer = async (label) => {
    [...notice().querySelectorAll("button")].find((b) => b.textContent === label).click();
    await drain();
  };

  doc.getElementById("reanalyze-btn").click();
  await drain();
  assert.ok(notice(), "a re-run asks first");
  assert.strictEqual(notice().parentElement, doc.getElementById("studio-notices"), "the ask is a notice at the top");
  await answer("Not now");
  assert.strictEqual(server.count("POST", "/api/v1/sessions/s1/jobs"), 0, "a declined re-run starts no job");

  chooseFile(window, doc.getElementById("file-input"), "take.wav");
  await drain();
  assert.ok(notice(), "an upload asks first");
  assert.strictEqual(window.location.hash, "#studio/s1", "the open report stays open while Studio asks");
  assert.deepStrictEqual(openSessions(doc), ["s1"]);
  await answer("Not now");
  assert.strictEqual(notice(), null);
  assert.strictEqual(window.location.hash, "#studio/s1", "a declined upload keeps the open report");
  assert.deepStrictEqual(openSessions(doc), ["s1"]);
  assert.strictEqual(server.count("POST", "/api/v1/jobs"), 0, "a declined upload saves nothing");

  chooseFile(window, doc.getElementById("file-input"), "take.wav");
  await drain();
  await answer("Download and analyze");
  assert.strictEqual(server.count("POST", "/api/v1/jobs"), 1, "the agreed upload is saved");
  assert.strictEqual(window.location.hash, "#studio", "the upload replaces the open report");
}

// Showing a saved report needs the runtime too. With it not installed, opening
// a report or a compare asks in the detail pane before the report is fetched.
// Not now leaves the library usable and the pane saying the report is not open,
// with Ask again. With the runtime installed nothing asks.
async function reportAsksBeforeRuntimeDownload() {
  const server = new FakeServer(TWO);
  const { window, doc } = await boot(server);
  let size = 22_400_000;
  window.vaTestModules.installDevice({ runtimeDownloadSize: async () => size });
  const pane = doc.getElementById("dashboard-main");
  // The ask is labelled; the declined reading is the notice with its title.
  const region = (name) => doc.querySelector(`[aria-label="${name}"]`)
    ?? [...doc.querySelectorAll(".va-notice")].find((n) => n.querySelector(".va-notice__title").textContent === name) ?? null;
  const button = (name, label) => [...region(name).querySelectorAll("button")].find((b) => b.textContent === label);

  libRow(doc, "s1").querySelector(".va-row__main").click();
  await drain();
  assert.ok(pane.contains(region("Analysis runtime download")), "opening a report asks in the detail pane");
  assert.ok(button("Analysis runtime download", "Download and open"));
  assert.strictEqual(server.count("GET", "/api/v1/sessions/s1"), 0, "the report is not fetched before the answer");
  assert.ok(!libraryPage(doc), "the library page gives way to the question");

  // Back while the question waits returns to the library; opening the report again asks again.
  await setHash(window, "studio");
  assert.strictEqual(region("Analysis runtime download"), null);
  assert.ok(libraryPage(doc), "the library page shows again");
  libRow(doc, "s1").querySelector(".va-row__main").click();
  await drain();
  assert.ok(pane.contains(region("Analysis runtime download")), "the waiting question shows again");
  assert.strictEqual(doc.activeElement, button("Analysis runtime download", "Download and open"));

  button("Analysis runtime download", "Not now").click();
  await drain();
  assert.strictEqual(region("Analysis runtime download"), null);
  assert.ok(pane.contains(region("This reading opens with the analyzer")), "the pane says the report is not open");
  assert.strictEqual(region("This reading opens with the analyzer").querySelector(".va-notice__caption").textContent,
    "The analyzer downloads once, then stays in this browser.");
  assert.strictEqual(server.count("GET", "/api/v1/sessions/s1"), 0, "a declined open fetches nothing");
  assert.ok(doc.getElementById("studio-player").classList.contains("hidden"));
  assert.ok(libRow(doc, "s2"), "the library stays");

  // Another row asks again, in place of the declined message.
  libRow(doc, "s2").querySelector(".va-row__main").click();
  await drain();
  assert.strictEqual(window.location.hash, "#studio/s2");
  assert.strictEqual(region("This reading opens with the analyzer"), null);
  assert.ok(pane.contains(region("Analysis runtime download")));
  button("Analysis runtime download", "Not now").click();
  await drain();

  button("This reading opens with the analyzer", "Download and open").click();
  await drain();
  button("Analysis runtime download", "Download and open").click();
  await drain();
  assert.strictEqual(server.count("GET", "/api/v1/sessions/s2"), 1, "the agreed report is fetched");
  assert.strictEqual(region("This reading opens with the analyzer"), null);
  assert.ok(!doc.getElementById("studio-player").classList.contains("hidden"), "the report shows");
  assert.deepStrictEqual(openSessions(doc), ["s2"]);

  // The runtime installed: opening a report and a compare asks nothing.
  size = 0;
  await setHash(window, "studio/s1");
  assert.strictEqual(region("Analysis runtime download"), null);
  assert.strictEqual(server.count("GET", "/api/v1/sessions/s1"), 1);
}

// A compare shows two saved reports, so it asks the same way; Ask again asks again.
async function compareAsksBeforeRuntimeDownload() {
  const server = new FakeServer(TWO);
  const { window, doc } = await boot(server);
  window.vaTestModules.installDevice({ runtimeDownloadSize: async () => 22_400_000 });
  // The ask is labelled; the declined reading is the notice with its title.
  const region = (name) => doc.querySelector(`[aria-label="${name}"]`)
    ?? [...doc.querySelectorAll(".va-notice")].find((n) => n.querySelector(".va-notice__title").textContent === name) ?? null;
  const button = (name, label) => [...region(name).querySelectorAll("button")].find((b) => b.textContent === label);

  await setHash(window, compareLogic.compareArg("s1", "s2"));
  assert.ok(button("Analysis runtime download", "Download and open"), "a compare asks first");
  button("Analysis runtime download", "Not now").click();
  await drain();
  assert.strictEqual(server.count("GET", "/api/v1/sessions/s1") + server.count("GET", "/api/v1/sessions/s2"), 0);
  button("This reading opens with the analyzer", "Download and open").click();
  await drain();
  button("Analysis runtime download", "Download and open").click();
  await drain();
  assert.strictEqual(server.count("GET", "/api/v1/sessions/s1"), 1);
  assert.strictEqual(server.count("GET", "/api/v1/sessions/s2"), 1);
  assert.strictEqual(region("This reading opens with the analyzer"), null);
  assert.ok(doc.getElementById("studio-compare"), "the agreed compare opens");
  assert.deepStrictEqual(notices(doc), []);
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
  assert.deepStrictEqual(notices(doc), [["error", "Couldn't finish take.wav",
    "The analysis failed. The recording is saved, so you can retry the analysis.", ["Try again", "Delete"]]],
    "a failed analysis names the take, the reason, Try again and Delete");
  assert.strictEqual(doc.activeElement.textContent, "Try again", "focus moves to Try again");

  press("Try again");
  await drain();
  assert.strictEqual(server.count("POST", "/api/v1/jobs/up1/analyze"), 1, "Try again runs the job again");
  assert.deepStrictEqual(sources.map((s) => s.url), ["/api/v1/jobs/up1/events", "/api/v1/jobs/up1/events"]);
  sources[1].emit("progress", JSON.stringify({ phase: "queued", fraction: 0, message: "queued", filename: "take.wav" }));
  await drain();
  assert.deepStrictEqual(notices(doc), [["progress", "Analyzing take.wav", "Waiting for the analyzer to start…", []]],
    "progress replaces the failure");

  sources[1].emit("error", JSON.stringify({ code: "INVALID_AUDIO", message: "Recording is empty and cannot be analyzed." }));
  await drain();
  assert.deepStrictEqual(notices(doc), [["error", "Couldn't finish take.wav",
    "This recording cannot be analyzed. It may be empty, silent, shorter than one second, or in a format the analyzer cannot read.",
    ["Delete"]]], "a recording that cannot be analyzed offers Delete only");
  press("Delete");
  await drain();
  assert.deepStrictEqual(notices(doc), [], "Delete clears the notice");
  assert.strictEqual(undoBar(doc).querySelector(".va-undo__text").textContent, "Deleted take.wav", "Delete offers Undo");
  await expireUndo();
  assert.strictEqual(server.count("DELETE", "/api/v1/sessions/up1"), 1, "Delete removes the failed take");
}


// Opening a recording shows the skeleton until it loads; the reading then replaces it.
async function readingLoads() {
  const server = new FakeServer(TWO);
  server.hold("s1");
  const { window, doc } = await boot(server);
  await setHash(window, "studio/s1");
  const skeleton = doc.querySelector("#dashboard-main .va-skeleton");
  assert.ok(skeleton, "the skeleton stands in while the reading loads");
  assert.strictEqual(skeleton.querySelector(".sr-only").textContent, "Loading s1.wav");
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
  assert.deepStrictEqual(notices(doc), [["error", "Couldn't open s1.wav", "Database is locked", ["Try again"]]]);
  assert.strictEqual(doc.activeElement.textContent, "Try again", "focus moves to Try again");

  answer = () => { throw new window.TypeError("Failed to fetch"); };
  Object.defineProperty(window.navigator, "onLine", { configurable: true, get: () => false });
  doc.activeElement.click();
  await drain();
  assert.deepStrictEqual(notices(doc), [["offline", "You're offline", "s1.wav opens when the connection is back.", ["Try again"]]]);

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
  assert.strictEqual(undoBar(doc).querySelector(".va-undo__text").textContent, "Deleted s1.wav");
  assert.deepStrictEqual(libraryOrder(doc), ["Undo bar", "s2"], "the Undo bar stands in its row's place");
  assert.strictEqual(doc.activeElement, undoBar(doc).querySelector("button"), "focus moves to Undo");
}

const CASES = {
  "upload-follows-job-events": uploadFollowsJobEvents,
  "job-failure-status": jobFailureStatus,
  "runtime-download-asks-first": runtimeDownloadAsksFirst,
  "report-asks-before-runtime-download": reportAsksBeforeRuntimeDownload,
  "compare-asks-before-runtime-download": compareAsksBeforeRuntimeDownload,
  "reading-loads": readingLoads,
  "reading-missing-id": readingMissingId,
  "reading-load-fails": readingLoadFails,
  "delete-open-reading": deleteOpenReading,
};

runCase(CASES, process.argv[2]);
