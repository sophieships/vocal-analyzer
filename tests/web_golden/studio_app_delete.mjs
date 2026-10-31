// jsdom cases for deleting from the Studio library behind the undo bar (#347,
// #906): the open session, an errored row, Undo, pagehide and a refused
// delete, driven through the booted shell.
//
// Usage: node studio_app_delete.mjs <case>   (prints "OK" on success)

import assert from "node:assert";

import { exitOnUnhandledRejection } from "./app-shell.mjs";
import { erroredJob, summary } from "./studio_app_fixture.mjs";
import {
  FakeServer, TWO, boot, drain, erroredRow, libRow, openSessions, operationError, rowAction, runCase, setHash,
  deleteRow, libraryOrder, notices, undoBar,
} from "./studio_app_harness.mjs";

exitOnUnhandledRejection();

// Deleting the open session closes the reading, drops the row and shows the undo
// bar at once; DELETE is sent only when the bar expires, and the row stays
// gone even when the reconciling refresh fails (#347, #906).
async function deleteOpenSession() {
  const server = new FakeServer(TWO);
  const { window, doc, expireUndo } = await boot(server);
  await setHash(window, "recordings/s1");
  assert.deepStrictEqual(openSessions(doc), ["s1"]);

  const listsBefore = server.count("GET", "/api/v1/sessions");
  server.library = new Error("network down");
  deleteRow(doc, "s1");
  await drain();
  assert.strictEqual(doc.querySelector('[role="dialog"]'), null, "a delete does not ask first");
  assert.strictEqual(server.count("DELETE", "/api/v1/sessions/s1"), 0, "nothing is sent while undo is offered");
  assert.deepStrictEqual(libraryOrder(doc), ["Undo bar", "s2"], "the bar stands in the row's place");
  assert.deepStrictEqual(openSessions(doc), [], "deleting the open session closes it");
  assert.strictEqual(window.location.hash, "#recordings", "the dangling deep link is dropped");
  const bar = undoBar(doc);
  assert.ok(bar, "the undo bar shows");
  assert.strictEqual(bar.getAttribute("role"), "status", "the bar is announced");
  assert.strictEqual(bar.querySelector(".va-undo__text").textContent, "Deleted s1");
  assert.strictEqual(doc.activeElement, bar.querySelector("button"), "focus moves to Undo");

  await expireUndo();
  assert.strictEqual(doc.activeElement, libRow(doc, "s2").querySelector(".va-row__main"), "focus moves on to the row now in its place");
  assert.strictEqual(server.count("DELETE", "/api/v1/sessions/s1"), 1, "the delete is sent when the bar expires");
  assert.ok(server.count("GET", "/api/v1/sessions") > listsBefore, "the library reconciles with the server");
  assert.strictEqual(libRow(doc, "s1"), null, "the deleted row is gone although the refresh failed");
  assert.ok(libRow(doc, "s2"), "other rows stay");
  assert.strictEqual(undoBar(doc), null, "the bar closes");
}

// Undo after deleting the open session sends nothing, brings the row back and
// reopens the reading with focus on its row.
async function undoDeleteOpenSession() {
  const server = new FakeServer(TWO);
  const { window, doc, undoTimers } = await boot(server);
  await setHash(window, "recordings/s1");
  deleteRow(doc, "s1");
  await drain();
  assert.strictEqual(libRow(doc, "s1"), null);

  const undo = undoBar(doc).querySelector("button");
  assert.strictEqual(undo.textContent, "Undo");
  undo.focus();
  undo.click();
  await drain();
  assert.strictEqual(undoTimers.size, 0, "Undo stops the timer");
  assert.strictEqual(server.count("DELETE", "/api/v1/sessions/s1"), 0, "Undo sends nothing");
  assert.ok(libRow(doc, "s1"), "the row is back");
  assert.strictEqual(window.location.hash, "#recordings/s1", "the reading reopens");
  assert.deepStrictEqual(openSessions(doc), ["s1"]);
  assert.strictEqual(doc.activeElement, libRow(doc, "s1").querySelector(".va-row__main"), "focus returns to the restored row");
  assert.strictEqual(undoBar(doc), null, "the bar closes");
}

// Leaving the page sends a pending delete at once.
async function pagehideSendsDelete() {
  const server = new FakeServer(TWO);
  const { window, doc } = await boot(server);
  deleteRow(doc, "s1");
  await drain();
  assert.strictEqual(server.count("DELETE", "/api/v1/sessions/s1"), 0);
  window.dispatchEvent(new window.Event("pagehide"));
  await drain();
  assert.strictEqual(server.count("DELETE", "/api/v1/sessions/s1"), 1, "pagehide sends the delete");
}

// A delete the store or server refuses brings the row back when the bar
// expires, and the status line carries the refusal's own message.
async function deleteFailureRestoresRow() {
  const server = new FakeServer(TWO);
  server.handlers.push(async (method, path) => {
    if (method === "DELETE" && path === "/api/v1/sessions/s1") {
      return operationError(500, "STORE_ERROR", "Vocal Analyzer was updated in another tab. Reload this page to continue.");
    }
    return undefined;
  });
  const { doc, expireUndo } = await boot(server);
  deleteRow(doc, "s1");
  await drain();
  assert.strictEqual(libRow(doc, "s1"), null);
  await expireUndo();
  assert.strictEqual(server.count("DELETE", "/api/v1/sessions/s1"), 1);
  assert.ok(libRow(doc, "s1"), "the row comes back");
  assert.deepStrictEqual(notices(doc), [["error", "Couldn't delete s1",
    "Vocal Analyzer was updated in another tab. Reload this page to continue.", ["Dismiss"]]],
    "the failure is an error notice naming the recording");
}

// An errored row deletes through the same deferred path.
async function deleteErrored() {
  const server = new FakeServer({ items: [], errored: [erroredJob("e1")] });
  const { doc, expireUndo } = await boot(server);
  rowAction(doc, erroredRow(doc, "e1"), "Delete recording");
  await drain();
  assert.strictEqual(doc.querySelector('[role="dialog"]'), null, "a delete does not ask first");
  assert.strictEqual(erroredRow(doc, "e1"), null, "the errored row leaves at once");
  assert.ok(undoBar(doc), "the undo bar shows");
  // The library is empty, so focus moves to Undo; the bar still runs out.
  assert.strictEqual(doc.activeElement, undoBar(doc).querySelector("button"));
  server.library = { items: [], errored: [] };
  await expireUndo();
  assert.strictEqual(server.count("DELETE", "/api/v1/sessions/e1"), 1, "the errored job is deleted");
  assert.strictEqual(erroredRow(doc, "e1"), null, "the errored row is gone");
}

// Deleting the only recording, open beside its reading, keeps the Undo bar in the
// list in place of the Empty state; once the delete is sent the Empty state shows,
// with focus on its Upload action.
async function deleteOnlySession() {
  const server = new FakeServer({ items: [summary("s1", "2026-06-02T10:00:00Z")] });
  const { window, doc, expireUndo } = await boot(server);
  await setHash(window, "recordings/s1");
  assert.deepStrictEqual(openSessions(doc), ["s1"]);

  deleteRow(doc, "s1");
  await drain();
  assert.deepStrictEqual(libraryOrder(doc), ["Undo bar"], "the bar stands where the row was");
  assert.strictEqual(doc.querySelector("#studio-library .va-empty"), null, "no Empty state while Undo is offered");
  assert.strictEqual(doc.activeElement, undoBar(doc).querySelector("button"), "focus moves to Undo");

  server.library = { items: [] };
  await expireUndo();
  assert.strictEqual(server.count("DELETE", "/api/v1/sessions/s1"), 1, "the delete is sent when the bar expires");
  assert.strictEqual(undoBar(doc), null, "the bar closes");
  assert.deepStrictEqual(libraryOrder(doc), [], "no row and no bar are left");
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
