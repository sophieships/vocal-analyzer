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

import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import assert from "node:assert";

import { JSDOM, VirtualConsole } from "jsdom";

const HERE = dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = resolve(HERE, "..", "..");
const STATIC_DIR = resolve(REPO_ROOT, "src/vocal_analyzer/web/static");

function readStatic(name) {
  return readFileSync(resolve(STATIC_DIR, name), "utf8");
}

const html = `<!doctype html><html><body>
  <div id="studio-library"></div>
  <script>${readStatic("dedup-fetch.js")}</script>
  <script>${readStatic("dom-helpers.js")}</script>
  <script>${readStatic("recordings-format.js")}</script>
  <script>${readStatic("studio-library.js")}</script>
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
  const Lib = window.VocalAnalyzerStudioLibrary;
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
    onDelete(id) { deleted.push(id); },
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
  assert.deepStrictEqual(deleted, ["e2"], "Delete reports the job id to app.js");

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

  // An errored-only library still surfaces the group (never "No recordings yet").
  fetchImpl = async () => listResponse({ items: [], errored: [errored("only", "boom")] });
  await Lib.refresh();
  await drain();
  assert.deepStrictEqual(erroredRows(), ["only"], "an errored-only library shows the group");
  assert.strictEqual(sessionRows().length, 0, "no session rows when there are no saved sessions");

  process.stdout.write("OK\n");
}

main().catch((err) => {
  process.stderr.write(`harness failed: ${err.stack || err.message}\n`);
  process.exit(1);
});
