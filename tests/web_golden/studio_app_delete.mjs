// jsdom cases for deleting from the Recordings page (LIBRARY.md; #347, #906), driven
// through the booted shell: a row's trash asks with the delete prompt and then deletes at once
// (the open session, an errored row, the only recording, a refused delete), while the Delete
// recording of an entry Studio cannot show still acts behind the undo bar (Undo, pagehide).
//
// Usage: node studio_app_delete.mjs <case>   (prints "OK" on success)

import assert from "node:assert";

import { exitOnUnhandledRejection } from "./app-shell.mjs";
import { erroredJob, summary } from "./studio_app_fixture.mjs";
import { jsonResponse } from "./boot-fetch.mjs";
import {
  FakeServer, TWO, answerDeletePrompt, boot, deletePrompt, drain, erroredRow, libRow, openSessions, operationError,
  pressTrash, runCase, setHash, deleteRow, libraryOrder, notices, undoBar,
} from "./studio_app_harness.mjs";

exitOnUnhandledRejection();

// A library whose s1 was saved by an older version: opened, it is the Empty state "Saved by an
// older version" whose Delete recording is the deferred delete behind the undo bar.
function olderServer() {
  const older = { id: "s1", label: null, filename: "s1.wav", timestamp: "2026-06-02T10:00:00Z", has_audio: false };
  const server = new FakeServer({ items: [{ ...older, headlines: {}, has_analysis: false }, TWO.items[1]] });
  server.handlers.push(async (method, path) => (method === "GET" && path === "/api/v1/sessions/s1"
    ? jsonResponse({ ...older, result: null }) : undefined));
  return server;
}
function standIn(doc) { return doc.querySelector("#dashboard-main .va-empty"); }
function deleteFromStandIn(doc) {
  const action = [...standIn(doc).querySelectorAll("button")].find((b) => b.textContent === "Delete recording");
  assert.ok(action, "the stand-in offers Delete recording");
  action.click();
}

// Deleting the open session from its row asks first; Delete closes the reading, drops the
// row and sends DELETE at once, and the row stays gone even when the reconciling refresh
// fails (#347, #906). No undo bar: the prompt said it can't be undone.
async function deleteOpenSession() {
  const server = new FakeServer(TWO);
  const { window, doc } = await boot(server);
  await setHash(window, "recordings/s1");
  assert.deepStrictEqual(openSessions(doc), ["s1"]);

  const listsBefore = server.count("GET", "/api/v1/sessions");
  server.library = new Error("network down");
  pressTrash(doc, libRow(doc, "s1"));
  await drain();
  assert.ok(deletePrompt(doc), "the trash asks first");
  assert.strictEqual(server.count("DELETE", "/api/v1/sessions/s1"), 0, "nothing is sent while the prompt is open");
  assert.deepStrictEqual(openSessions(doc), ["s1"], "the reading stays open behind the prompt");
  answerDeletePrompt(doc);
  await drain();
  assert.strictEqual(server.count("DELETE", "/api/v1/sessions/s1"), 1, "Delete sends the delete at once");
  assert.deepStrictEqual(openSessions(doc), [], "deleting the open session closes it");
  assert.strictEqual(window.location.hash, "#recordings", "the dangling deep link is dropped");
  assert.strictEqual(undoBar(doc), null, "no undo bar");
  assert.ok(server.count("GET", "/api/v1/sessions") > listsBefore, "the library reconciles with the server");
  assert.deepStrictEqual(libraryOrder(doc), ["s2"], "the deleted row is gone although the refresh failed");
  assert.strictEqual(doc.activeElement, libRow(doc, "s2").querySelector(".va-row__main"), "focus moves to the row now in its place");
}

// The stand-in's Delete recording keeps the undo bar: Undo sends nothing, brings the row back
// and reopens the entry with focus on its row.
async function undoDeleteOpenSession() {
  const server = olderServer();
  const { window, doc, undoTimers } = await boot(server);
  await setHash(window, "recordings/s1");
  assert.ok(standIn(doc), "the entry opens as its stand-in");
  deleteFromStandIn(doc);
  await drain();
  assert.strictEqual(libRow(doc, "s1"), null);
  assert.deepStrictEqual(libraryOrder(doc), ["Undo bar", "s2"], "the bar stands in the row's place");
  assert.strictEqual(undoBar(doc).querySelector(".va-undo__text").textContent, "Deleted s1");
  assert.strictEqual(server.count("DELETE", "/api/v1/sessions/s1"), 0, "nothing is sent while undo is offered");

  const undo = undoBar(doc).querySelector("button");
  assert.strictEqual(undo.textContent, "Undo");
  undo.focus();
  undo.click();
  await drain();
  assert.strictEqual(undoTimers.size, 0, "Undo stops the timer");
  assert.strictEqual(server.count("DELETE", "/api/v1/sessions/s1"), 0, "Undo sends nothing");
  assert.ok(libRow(doc, "s1"), "the row is back");
  assert.strictEqual(window.location.hash, "#recordings/s1", "the entry reopens");
  assert.ok(standIn(doc), "as its stand-in");
  assert.strictEqual(doc.activeElement, libRow(doc, "s1").querySelector(".va-row__main"), "focus returns to the restored row");
  assert.strictEqual(undoBar(doc), null, "the bar closes");
}

// Leaving the page sends the pending delete at once.
async function pagehideSendsDelete() {
  const server = olderServer();
  const { window, doc } = await boot(server);
  await setHash(window, "recordings/s1");
  deleteFromStandIn(doc);
  await drain();
  assert.strictEqual(server.count("DELETE", "/api/v1/sessions/s1"), 0);
  window.dispatchEvent(new window.Event("pagehide"));
  await drain();
  assert.strictEqual(server.count("DELETE", "/api/v1/sessions/s1"), 1, "pagehide sends the delete");
}

// A delete the store or server refuses brings the row back, and the error notice carries the
// refusal's own message.
async function deleteFailureRestoresRow() {
  const server = new FakeServer(TWO);
  server.handlers.push(async (method, path) => {
    if (method === "DELETE" && path === "/api/v1/sessions/s1") {
      return operationError(500, "STORE_ERROR", "Vocal Analyzer was updated in another tab. Reload this page to continue.");
    }
    return undefined;
  });
  const { doc } = await boot(server);
  deleteRow(doc, "s1");
  await drain();
  assert.strictEqual(server.count("DELETE", "/api/v1/sessions/s1"), 1);
  assert.ok(libRow(doc, "s1"), "the row comes back");
  assert.deepStrictEqual(notices(doc), [["error", "Couldn't delete s1",
    "Vocal Analyzer was updated in another tab. Reload this page to continue.", ["Dismiss"]]],
    "the failure is an error notice naming the recording");
}

// An errored row's trash asks with the failed analysis's own words and deletes the job at once.
async function deleteErrored() {
  const server = new FakeServer({ items: [], errored: [erroredJob("e1")] });
  const { doc } = await boot(server);
  pressTrash(doc, erroredRow(doc, "e1"));
  await drain();
  const prompt = deletePrompt(doc);
  assert.strictEqual(prompt.querySelector(".va-sheet__title").textContent, "Delete this recording?");
  assert.strictEqual(prompt.querySelector(".va-sheet__body").textContent,
    "e1. Its file and its failed analysis are deleted. This can't be undone.");
  server.library = { items: [], errored: [] };
  answerDeletePrompt(doc);
  await drain();
  assert.strictEqual(server.count("DELETE", "/api/v1/sessions/e1"), 1, "the errored job is deleted");
  assert.strictEqual(erroredRow(doc, "e1"), null, "the errored row is gone");
  assert.strictEqual(undoBar(doc), null, "no undo bar");
}

// Deleting the only recording, open beside its reading, leaves the Empty state with focus on
// its Upload action.
async function deleteOnlySession() {
  const server = new FakeServer({ items: [summary("s1", "2026-06-02T10:00:00Z")] });
  const { window, doc } = await boot(server);
  await setHash(window, "recordings/s1");
  assert.deepStrictEqual(openSessions(doc), ["s1"]);

  server.library = { items: [] };
  deleteRow(doc, "s1");
  await drain();
  assert.strictEqual(server.count("DELETE", "/api/v1/sessions/s1"), 1);
  assert.deepStrictEqual(libraryOrder(doc), [], "no row is left");
  assert.deepStrictEqual(openSessions(doc), []);
  const empty = doc.querySelector("#studio-library .va-empty");
  assert.ok(empty, "the Empty state shows");
  assert.strictEqual(empty.querySelector("h2").textContent, "No recordings yet");
  assert.strictEqual(doc.activeElement, empty.querySelector("button"), "focus moves to Upload a recording");
  assert.strictEqual(doc.activeElement.textContent, "Upload a recording");
}

const CASES = {
  "delete-open-session": deleteOpenSession,
  "delete-errored": deleteErrored,
  "delete-only-session": deleteOnlySession,
  "undo-delete-open-session": undoDeleteOpenSession,
  "pagehide-sends-delete": pagehideSendsDelete,
  "delete-failure-restores-row": deleteFailureRestoresRow,
};

runCase(CASES, process.argv[2]);
