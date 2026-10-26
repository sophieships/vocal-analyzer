// jsdom cases for deleting from the Studio rail behind the undo bar (#347,
// #906): the open session, an errored row, Undo, pagehide and a refused
// delete, driven through the booted shell.
//
// Usage: node studio_app_delete.mjs <case>   (prints "OK" on success)

import assert from "node:assert";

import { exitOnUnhandledRejection } from "./app-shell.mjs";
import { erroredJob } from "./studio_app_fixture.mjs";
import {
  FakeServer, TWO, boot, drain, erroredRow, libRow, operationError, pressedRows, runCase, setHash,
  statusIsError, statusText, undoBar,
} from "./studio_app_harness.mjs";

exitOnUnhandledRejection();

// Deleting the open session closes the pane, drops the row and shows the undo
// bar at once; DELETE is sent only when the bar expires, and the row stays
// gone even when the reconciling refresh fails (#347, #906).
async function deleteOpenSession() {
  const server = new FakeServer(TWO);
  const { window, doc, expireUndo } = await boot(server);
  await setHash(window, "studio/s1");
  assert.deepStrictEqual(pressedRows(doc), ["s1"]);

  const listsBefore = server.count("GET", "/api/v1/sessions");
  server.library = new Error("network down");
  libRow(doc, "s1").querySelector(".lib-row-del").click();
  await drain();
  assert.strictEqual(doc.querySelector('[role="dialog"]'), null, "a delete does not ask first");
  assert.strictEqual(server.count("DELETE", "/api/v1/sessions/s1"), 0, "nothing is sent while undo is offered");
  assert.strictEqual(libRow(doc, "s1"), null, "the row leaves at once");
  assert.deepStrictEqual(pressedRows(doc), [], "deleting the open session closes it");
  assert.strictEqual(window.location.hash, "#studio", "the dangling deep link is dropped");
  const bar = undoBar(doc);
  assert.ok(bar, "the undo bar shows");
  assert.strictEqual(bar.getAttribute("role"), "status", "the bar is announced");
  assert.strictEqual(bar.querySelector(".va-undo__text").textContent, "Deleted s1.wav");
  assert.strictEqual(doc.activeElement, libRow(doc, "s2").querySelector(".lib-row-main"), "focus moves to the next row");

  await expireUndo();
  assert.strictEqual(server.count("DELETE", "/api/v1/sessions/s1"), 1, "the delete is sent when the bar expires");
  assert.ok(server.count("GET", "/api/v1/sessions") > listsBefore, "the rail reconciles with the server");
  assert.strictEqual(libRow(doc, "s1"), null, "the deleted row is gone although the refresh failed");
  assert.ok(libRow(doc, "s2"), "other rows stay");
  assert.strictEqual(undoBar(doc), null, "the bar closes");
}

// Undo after deleting the open session sends nothing, brings the row back and
// reopens the reading with focus on its row.
async function undoDeleteOpenSession() {
  const server = new FakeServer(TWO);
  const { window, doc, undoTimers } = await boot(server);
  await setHash(window, "studio/s1");
  libRow(doc, "s1").querySelector(".lib-row-del").click();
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
  assert.strictEqual(window.location.hash, "#studio/s1", "the reading reopens");
  assert.deepStrictEqual(pressedRows(doc), ["s1"]);
  assert.strictEqual(doc.activeElement, libRow(doc, "s1").querySelector(".lib-row-main"), "focus returns to the restored row");
  assert.strictEqual(undoBar(doc), null, "the bar closes");
}

// Leaving the page sends a pending delete at once.
async function pagehideSendsDelete() {
  const server = new FakeServer(TWO);
  const { window, doc } = await boot(server);
  libRow(doc, "s1").querySelector(".lib-row-del").click();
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
  libRow(doc, "s1").querySelector(".lib-row-del").click();
  await drain();
  assert.strictEqual(libRow(doc, "s1"), null);
  await expireUndo();
  assert.strictEqual(server.count("DELETE", "/api/v1/sessions/s1"), 1);
  assert.ok(libRow(doc, "s1"), "the row comes back");
  assert.ok(statusIsError(doc), "the failure is shown as an error");
  assert.strictEqual(
    statusText(doc),
    "Failed to delete session: Vocal Analyzer was updated in another tab. Reload this page to continue.",
  );
}

// An errored row deletes through the same deferred path.
async function deleteErrored() {
  const server = new FakeServer({ items: [], errored: [erroredJob("e1")] });
  const { doc, expireUndo } = await boot(server);
  erroredRow(doc, "e1").querySelector(".lib-row-del").click();
  await drain();
  assert.strictEqual(doc.querySelector('[role="dialog"]'), null, "a delete does not ask first");
  assert.strictEqual(erroredRow(doc, "e1"), null, "the errored row leaves at once");
  assert.ok(undoBar(doc), "the undo bar shows");
  // The rail is empty, so focus moves to Undo; the bar still runs out.
  assert.strictEqual(doc.activeElement, undoBar(doc).querySelector("button"));
  server.library = { items: [], errored: [] };
  await expireUndo();
  assert.strictEqual(server.count("DELETE", "/api/v1/sessions/e1"), 1, "the errored job is deleted");
  assert.strictEqual(erroredRow(doc, "e1"), null, "the errored row is gone");
}

const CASES = {
  "delete-open-session": deleteOpenSession,
  "delete-errored": deleteErrored,
  "undo-delete-open-session": undoDeleteOpenSession,
  "pagehide-sends-delete": pagehideSendsDelete,
  "delete-failure-restores-row": deleteFailureRestoresRow,
};

runCase(CASES, process.argv[2]);
