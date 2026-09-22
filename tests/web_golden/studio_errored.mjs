// jsdom harness for the Studio library's failed-analysis group (#348). It boots
// studio-library.js in isolation (plus its shared deps — dom-helpers.js,
// recordings-format.js, dedup-fetch.js) against a controllable fetch, then
// drives, in order:
//   1. render: an errored job renders as a distinct .lib-row-errored row
//      carrying its error message (via textContent — no raw HTML), never as a
//      selectable session row, under its own quiet heading;
//   2. retry: the Retry control reports the job id to app.js (onRetry) and
//      optimistically drops the row;
//   3. delete: the Delete control reports the id to app.js (onDelete), and
//      removeLocal prunes the errored row — a failing reconcile refresh must
//      not resurrect it.
//
// Usage: node studio_errored.mjs   (no args; prints "OK" on success)

import { createRequire } from "node:module";
const require = createRequire(import.meta.url);
import { dirname, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import assert from "node:assert";

import { JSDOM, VirtualConsole } from "jsdom";

const HERE = dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = resolve(HERE, "..", "..");
const STATIC_DIR = resolve(REPO_ROOT, "src/vocal_analyzer/web/static");


const html = `<!doctype html><html><body>
  <div id="studio-library"></div>
</body></html>`;

const virtualConsole = new VirtualConsole();
const warnings = [];
virtualConsole.on("warn", (...args) => warnings.push(args.map(String).join(" ")));
virtualConsole.on("error", (...args) => {
  process.stderr.write(`[console.error] ${args.map(String).join(" ")}\n`);
});
virtualConsole.on("jsdomError", (err) => {
  process.stderr.write(`[jsdom] ${err.stack || err.message}\n`);
});

let fetchImpl = null;

const dom = new JSDOM(html, {
  runScripts: "dangerously",
  virtualConsole,
  url: pathToFileURL(resolve(STATIC_DIR, "index.html")).href,
  beforeParse(window) {
    window.apiClient = {
      listSessions: () => "/api/v1/sessions",
      analyzeHeldJob: (id) => "/api/v1/jobs/" + id + "/analyze",
    };
    window.fetch = (...args) => fetchImpl(...args);
  },
});

const { window } = dom;
Object.assign(globalThis, {window, document: window.document, localStorage: {getItem: () => null, setItem() {}}});
console.warn = (...args) => warnings.push(args.map(String).join(' '));
const {installApplication, application} = require(resolve(REPO_ROOT, 'web/app/application/bootstrap.ts'));
installApplication({...application, listSessions: async (cursor) => {
  const response = await fetchImpl('/api/v1/sessions' + (cursor ? '?cursor=' + cursor : ''));
  if (!response.ok) throw new Error('Session list failed');
  return response.json();
}});
const {studioLibrary: Lib} = require(resolve(REPO_ROOT, 'web/app/studio/studio-library.ts'));

function erroredRows() {
  return Array.from(window.document.querySelectorAll(".lib-row-errored")).map((r) =>
    r.getAttribute("data-errored-id"),
  );
}
function sessionRows() {
  return Array.from(window.document.querySelectorAll(".lib-row:not(.lib-row-errored)")).map((r) =>
    r.getAttribute("data-session-id"),
  );
}

async function drain(rounds = 6) {
  for (let i = 0; i < rounds; i += 1) {
    await new Promise((r) => setImmediate(r));
  }
}

function listResponse(body) {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { "Content-Type": "application/json" },
  });
}

function session(id) {
  return { id, filename: `${id}.wav`, timestamp: "2026-06-01T10:00:00Z" };
}
function errored(id, message) {
  return {
    id,
    label: null,
    filename: `${id}.wav`,
    timestamp: "2026-06-01T10:00:00Z",
    error: message,
    has_audio: true,
  };
}

async function main() {
  assert.ok(Lib, "library module booted");

  const retried = [];
  const deleted = [];

  // Phase 1 — render: one saved session + two failed analyses.
  fetchImpl = async () => listResponse({
    items: [session("s1")],
    errored: [errored("e1", "Analysis failed: dispersion crash"), errored("e2", "boom")],
  });
  Lib.init({
    onSelect() {},
    // Errored rows flag themselves so app.js can pick accurate confirm copy.
    onDelete(id, opts) { deleted.push({ id, errored: !!(opts && opts.errored) }); },
    onCompare() {},
    onRetry(id) { retried.push(id); },
  });
  await drain();

  assert.deepStrictEqual(sessionRows(), ["s1"], "the saved session renders as an ordinary row");
  assert.deepStrictEqual(erroredRows(), ["e1", "e2"], "both failed analyses render in the group");

  // The error message is present as text (textContent, not raw HTML).
  const firstMsg = window.document.querySelector(
    '.lib-row-errored[data-errored-id="e1"] .lib-row-errmsg',
  );
  assert.ok(firstMsg, "the errored row carries a message element");
  assert.strictEqual(
    firstMsg.textContent,
    "Analysis failed: dispersion crash",
    "the failure reason is shown verbatim",
  );
  // The quiet heading labels the group.
  assert.ok(
    window.document.querySelector(".lib-errored-head"),
    "the failed-analysis group has its own heading",
  );

  // Phase 2 — retry: the Retry control reports the id to app.js (onRetry) and
  // app.js's removeErrored drops the row optimistically.
  const retryBtn = window.document.querySelector(
    '.lib-row-errored[data-errored-id="e1"] .lib-row-retry',
  );
  assert.ok(retryBtn, "the errored row has a Retry control");
  retryBtn.dispatchEvent(new window.Event("click"));
  await drain();
  assert.deepStrictEqual(retried, ["e1"], "Retry reports the job id to app.js");

  Lib.removeErrored("e1");
  await drain(1);
  assert.deepStrictEqual(erroredRows(), ["e2"], "removeErrored drops the retried row");

  // Phase 3 — delete: the Delete control routes through app.js's shared
  // onDelete, and removeLocal prunes the errored row (a failing reconcile
  // refresh must not resurrect it — #347).
  const delBtn = window.document.querySelector(
    '.lib-row-errored[data-errored-id="e2"] .lib-row-del',
  );
  assert.ok(delBtn, "the errored row has a Delete control");
  delBtn.dispatchEvent(new window.Event("click"));
  await drain();
  assert.deepStrictEqual(
    deleted, [{ id: "e2", errored: true }],
    "Delete reports the job id with the errored flag (accurate confirm copy)",
  );

  Lib.removeLocal("e2"); // app.js's confirmed-delete optimistic drop
  await drain(1);
  assert.deepStrictEqual(erroredRows(), [], "removeLocal prunes the errored row too");
  fetchImpl = async () => { throw new Error("network down"); };
  await Lib.refresh();
  await drain();
  assert.deepStrictEqual(
    erroredRows(), [],
    "a failed post-delete refresh does not resurrect the errored row",
  );

  // Phase 4 — busy: while a retry request is outstanding (app.js drives the
  // flag), the row's controls disable so a double-click can't double-submit.
  fetchImpl = async () => listResponse({ items: [], errored: [errored("b1", "boom")] });
  await Lib.refresh();
  await drain();
  Lib.setErroredBusy("b1", true);
  await drain(1);
  const busyRetry = window.document.querySelector(
    '.lib-row-errored[data-errored-id="b1"] .lib-row-retry',
  );
  const busyDel = window.document.querySelector(
    '.lib-row-errored[data-errored-id="b1"] .lib-row-del',
  );
  assert.ok(busyRetry.hasAttribute("disabled"), "Retry disables while the request is in flight");
  assert.ok(busyDel.hasAttribute("disabled"), "Delete disables while the request is in flight");
  const retriesBefore = retried.length;
  busyRetry.dispatchEvent(new window.Event("click"));
  await drain(1);
  assert.strictEqual(retried.length, retriesBefore, "a busy row's Retry click is ignored");
  Lib.setErroredBusy("b1", false);
  await drain(1);
  assert.ok(
    !window.document
      .querySelector('.lib-row-errored[data-errored-id="b1"] .lib-row-retry')
      .hasAttribute("disabled"),
    "clearing the busy flag re-enables the controls",
  );

  // Phase 5 — pruned audio: has_audio:false means a Retry could only 404, so
  // the row is delete-only with an honest hint. Also: an errored-only library
  // still surfaces the group (never "No recordings yet").
  const noAudio = errored("only", "boom");
  noAudio.has_audio = false;
  fetchImpl = async () => listResponse({ items: [], errored: [noAudio] });
  await Lib.refresh();
  await drain();
  assert.deepStrictEqual(erroredRows(), ["only"], "an errored-only library shows the group");
  assert.strictEqual(sessionRows().length, 0, "no session rows when there are no saved sessions");
  const prunedRow = window.document.querySelector('.lib-row-errored[data-errored-id="only"]');
  assert.strictEqual(
    prunedRow.querySelector(".lib-row-retry"), null,
    "a row without audio offers no Retry",
  );
  assert.ok(prunedRow.querySelector(".lib-row-del"), "delete stays available");
  assert.ok(
    prunedRow.textContent.includes("Audio no longer available — delete only."),
    "the delete-only hint explains why Retry is missing",
  );

  process.stdout.write("OK\n");
}

main().catch((err) => {
  process.stderr.write(`harness failed: ${err.stack || err.message}\n`);
  process.exit(1);
});
