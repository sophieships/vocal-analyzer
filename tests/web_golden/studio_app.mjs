// jsdom harness for the Studio surface's app.ts wiring: the library rail, the
// single-session detail pane, the errored-job Retry/Delete flows, the A/B
// compare view, and the shell around them (routes, uploads and job events,
// Whisper defaults, the live-take handoff), driven
// through the booted shell the way a user drives them (row clicks, hash
// routes, form input, confirm dialogs) against a controllable fetch.
//
// Usage: node studio_app.mjs <case>   (prints "OK" on success)
// Each case boots a fresh shell and self-asserts; see CASES at the bottom.

import { createRequire } from "node:module";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import assert from "node:assert";

import { VirtualConsole } from "jsdom";

import { bootAppShell, exitOnUnhandledRejection } from "./app-shell.mjs";
import { bootBodyKey, defaultBootBodies, jsonResponse } from "./boot-fetch.mjs";
import { erroredJob, FULL_RESULT, RESULT, sessionPayload, summary } from "./studio_app_fixture.mjs";
import { sketchObjectUrls, sketchParams, sketchRow } from "./studio_sketch_fixture.mjs";

exitOnUnhandledRejection();

const require = createRequire(import.meta.url);
const HERE = dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = resolve(HERE, "..", "..");
const { authErrorMessage } = require(resolve(REPO_ROOT, "web/app/shared/auth-fetch.ts"));
const compareLogic = require(resolve(REPO_ROOT, "web/app/studio/compare-logic.ts"));
const recFormat = require(resolve(REPO_ROOT, "web/app/recordings-format.ts"));
const { HEADLINE_METRICS } = require(resolve(REPO_ROOT, "web/app/descriptors.ts"));

// A request body as the server would read it: JSON parsed, form fields as
// strings with files reduced to their names.
function requestBody(body) {
  if (body == null) return null;
  if (typeof body === "string") return JSON.parse(body);
  return Object.fromEntries(
    [...body.entries()].map(([key, value]) => [key, typeof value === "string" ? value : value.name]),
  );
}

function operationError(status, code, message, details) {
  return jsonResponse({ code, message, details: details || null }, status);
}

// The server side of one case. `library` is what GET /sessions answers;
// `handlers` may answer any other request first (return undefined to fall
// through). Every request is recorded in `calls`.
class FakeServer {
  constructor(library) {
    this.library = library;
    this.handlers = [];
    this.calls = [];
    this.gates = {};
  }

  // Hold GET /sessions/{id} until release(id) is called.
  hold(id) {
    let open;
    const gate = new Promise((r) => { open = r; });
    this.gates[id] = { gate, open };
  }

  release(id) {
    this.gates[id].open();
  }

  bodies(method, path) {
    return this.calls.filter((c) => c.method === method && c.path === path).map((c) => c.body);
  }

  count(method, path) {
    return this.calls.filter((c) => c.method === method && c.path === path).length;
  }

  async fetch(input, init) {
    const url = typeof input === "string" ? input : input.url;
    const method = (init && init.method) || "GET";
    const path = new URL(url, "http://localhost").pathname;
    this.calls.push({ method, path, body: requestBody(init && init.body) });
    for (const handler of this.handlers) {
      const answer = await handler(method, path, init);
      if (answer !== undefined) return answer;
    }
    if (method === "GET" && path === "/api/v1/sessions") {
      if (this.library instanceof Error) throw this.library;
      return jsonResponse({ items: this.library.items, errored: this.library.errored || [], next_cursor: null });
    }
    const one = path.match(/^\/api\/v1\/sessions\/([^/]+)$/);
    if (one && method === "GET") {
      const id = decodeURIComponent(one[1]);
      if (this.gates[id]) await this.gates[id].gate;
      return jsonResponse(sessionPayload(id));
    }
    if (one && method === "DELETE") {
      const id = decodeURIComponent(one[1]);
      if (!(this.library instanceof Error)) {
        this.library = {
          items: this.library.items.filter((s) => s.id !== id),
          errored: (this.library.errored || []).filter((e) => e.id !== id),
        };
      }
      return new Response(null, { status: 204 });
    }
    if (method === "GET") {
      const key = bootBodyKey(url);
      if (key) return jsonResponse(defaultBootBodies()[key]);
    }
    throw new Error(`studio_app harness has no route for ${method} ${url}`);
  }
}

// jsdom queues hashchange as a task, so each round yields to timers as well
// as to settled promises.
async function drain(rounds = 10) {
  for (let i = 0; i < rounds; i += 1) {
    await new Promise((r) => setTimeout(r, 0));
    await new Promise((r) => setImmediate(r));
  }
}

// `storage`: entries to seed into localStorage before the app runs, or
// "throws" for a browser whose storage access throws (private mode).
async function boot(server, storage = {}, hash = "analyze") {
  const virtualConsole = new VirtualConsole();
  virtualConsole.on("jsdomError", (err) => process.stderr.write(`[jsdom] ${err.message}\n`));
  virtualConsole.on("error", (...args) => process.stderr.write(`[console.error] ${args.map(String).join(" ")}\n`));
  const confirms = [];
  const sources = [];
  const sockets = [];
  const canvasCalls = { texts: [] };
  const dom = await bootAppShell({
    // An http origin: jsdom refuses history.replaceState on file: URLs.
    url: "http://localhost/index.html#" + hash,
    virtualConsole,
    beforeParse(window) {
      window.fetch = (input, init) => server.fetch(input, init);
      if (storage === "throws") {
        Object.defineProperty(window, "localStorage", {
          get() { throw new window.DOMException("storage disabled", "SecurityError"); },
        });
      } else {
        for (const [key, value] of Object.entries(storage)) window.localStorage.setItem(key, value);
      }
      // Count every 2D-context call so a case can tell whether a canvas drew.
      window.HTMLCanvasElement.prototype.getContext = function () {
        return new Proxy({}, {
          get(_target, name) {
            return (...args) => {
              canvasCalls[name] = (canvasCalls[name] || 0) + 1;
              if (name === "fillText") canvasCalls.texts.push(String(args[0]));
              if (name === "measureText") return { width: String(args[0]).length * 5.4 };
            };
          },
        });
      };
      window.HTMLCanvasElement.prototype.getBoundingClientRect = function () {
        return { width: 720, height: 252, left: 0, right: 720, top: 0, bottom: 252 };
      };
      // jsdom has no layout, so it does not implement scrolling an element into view.
      window.Element.prototype.scrollIntoView = function () {};
      window.HTMLMediaElement.prototype.play = function () { return Promise.resolve(); };
      window.HTMLMediaElement.prototype.pause = function () {};
      window.HTMLMediaElement.prototype.load = function () {
        window.setTimeout(() => this.dispatchEvent(new window.Event("loadedmetadata")), 0);
      };
      window.confirm = (message) => {
        confirms.push(message);
        return window.__confirmAnswer !== false;
      };
      window.WebSocket = class {
        constructor(url) {
          this.url = url;
          sockets.push(this);
        }
        send() {}
        close() {}
      };
      window.EventSource = class {
        constructor(url) {
          this.url = url;
          this.listeners = {};
          this.closed = false;
          sources.push(this);
        }
        addEventListener(name, fn) { this.listeners[name] = fn; }
        emit(name, data) { if (!this.closed && this.listeners[name]) this.listeners[name]({ data }); }
        close() { this.closed = true; }
      };
    },
  });
  await drain();
  return { window: dom.window, doc: dom.window.document, confirms, sources, sockets, canvasCalls };
}

async function setHash(window, hash) {
  window.location.hash = hash;
  await drain();
}

function libRow(doc, id) {
  return doc.querySelector(`#studio-library .lib-row[data-session-id="${id}"]`);
}
function erroredRow(doc, id) {
  return doc.querySelector(`#studio-library .lib-row-errored[data-errored-id="${id}"]`);
}
function pressedRows(doc) {
  return Array.from(doc.querySelectorAll('#studio-library .lib-row-main[aria-pressed="true"]'))
    .map((b) => b.closest(".lib-row").getAttribute("data-session-id"));
}
function statusText(doc) {
  return doc.getElementById("status-text").textContent;
}
function statusIsError(doc) {
  return doc.getElementById("studio-status").classList.contains("is-error");
}

const TWO = { items: [summary("s1", "2026-06-02T10:00:00Z"), summary("s2", "2026-06-01T10:00:00Z")] };

// A row click opens that session in the detail pane and marks it active;
// closing the pane clears the mark.
async function selectAndClose() {
  const server = new FakeServer(TWO);
  const { window, doc } = await boot(server);
  assert.ok(libRow(doc, "s1"), "the rail renders inside the booted Studio shell");

  libRow(doc, "s1").querySelector(".lib-row-main").click();
  await drain();
  assert.strictEqual(window.location.hash, "#analyze/s1", "a row click routes to the session");
  assert.strictEqual(server.count("GET", "/api/v1/sessions/s1"), 1, "the session is fetched");
  assert.deepStrictEqual(pressedRows(doc), ["s1"], "the loaded session's row is marked active");
  assert.ok(libRow(doc, "s1").classList.contains("on"));

  doc.getElementById("close-session-btn").click();
  await drain();
  assert.deepStrictEqual(pressedRows(doc), [], "closing the pane clears the active row");
  assert.strictEqual(window.location.hash, "#analyze", "closing drops the session deep link");
}

// Deleting the open session asks first, sends DELETE, closes the pane and
// drops the row even when the reconciling refresh fails (#347).
async function deleteOpenSession() {
  const server = new FakeServer(TWO);
  const { window, doc, confirms } = await boot(server);
  await setHash(window, "analyze/s1");
  assert.deepStrictEqual(pressedRows(doc), ["s1"]);

  window.__confirmAnswer = false;
  libRow(doc, "s1").querySelector(".lib-row-del").click();
  await drain();
  assert.strictEqual(confirms.length, 1, "delete asks for confirmation");
  assert.ok(!/failed analysis/i.test(confirms[0]), "a saved session's confirm names a session");
  assert.strictEqual(server.count("DELETE", "/api/v1/sessions/s1"), 0, "a declined confirm deletes nothing");
  assert.ok(libRow(doc, "s1"), "a declined confirm keeps the row");

  window.__confirmAnswer = true;
  const listsBefore = server.count("GET", "/api/v1/sessions");
  server.library = new Error("network down");
  libRow(doc, "s1").querySelector(".lib-row-del").click();
  await drain();
  assert.strictEqual(server.count("DELETE", "/api/v1/sessions/s1"), 1, "a confirmed delete sends DELETE");
  assert.ok(server.count("GET", "/api/v1/sessions") > listsBefore, "the rail reconciles with the server");
  assert.strictEqual(libRow(doc, "s1"), null, "the deleted row is gone although the refresh failed");
  assert.ok(libRow(doc, "s2"), "other rows stay");
  assert.deepStrictEqual(pressedRows(doc), [], "deleting the open session closes it");
  assert.strictEqual(window.location.hash, "#analyze", "the dangling deep link is dropped");
}

// An errored row deletes through the same path, with confirm copy that names
// a failed analysis rather than a saved session.
async function deleteErrored() {
  const server = new FakeServer({ items: [], errored: [erroredJob("e1")] });
  const { doc, confirms } = await boot(server);
  erroredRow(doc, "e1").querySelector(".lib-row-del").click();
  await drain();
  assert.strictEqual(confirms.length, 1);
  assert.ok(/failed analysis/i.test(confirms[0]), "the confirm names a failed analysis");
  assert.strictEqual(server.count("DELETE", "/api/v1/sessions/e1"), 1, "the errored job is deleted");
  assert.strictEqual(erroredRow(doc, "e1"), null, "the errored row is gone");
}

// Retry POSTs the analyze go-signal once (a double-click while the request is
// outstanding is ignored), drops the row, and watches the re-queued job. The
// rail refreshes when the job fails again, so the take returns to the group.
async function retryThenFailAgain() {
  const server = new FakeServer({ items: [], errored: [erroredJob("e1")] });
  let openPost;
  const postGate = new Promise((r) => { openPost = r; });
  server.handlers.push(async (method, path) => {
    if (method === "POST" && path === "/api/v1/jobs/e1/analyze") {
      await postGate;
      return jsonResponse({ job_id: "e1" }, 202);
    }
    return undefined;
  });
  const { doc, sources } = await boot(server);

  erroredRow(doc, "e1").querySelector(".lib-row-retry").click();
  await drain();
  assert.ok(erroredRow(doc, "e1").querySelector(".lib-row-retry").disabled, "Retry disables while in flight");
  assert.ok(erroredRow(doc, "e1").querySelector(".lib-row-del").disabled, "Delete disables while in flight");
  erroredRow(doc, "e1").querySelector(".lib-row-retry").dispatchEvent(new doc.defaultView.Event("click"));
  await drain();
  openPost();
  await drain();
  assert.strictEqual(server.count("POST", "/api/v1/jobs/e1/analyze"), 1, "a double-click sends one POST");
  assert.strictEqual(erroredRow(doc, "e1"), null, "a successful retry drops the errored row");
  assert.ok(!statusIsError(doc), "a successful retry shows no error");
  const source = sources.find((s) => s.url.includes("/jobs/e1/events"));
  assert.ok(source, "the retried job's progress stream is opened");

  const listsBefore = server.count("GET", "/api/v1/sessions");
  server.library = { items: [], errored: [erroredJob("e1")] };
  source.emit("error", JSON.stringify({ code: "ANALYSIS_FAILED", message: "boom again" }));
  await drain();
  assert.ok(server.count("GET", "/api/v1/sessions") > listsBefore, "a job error refreshes the rail");
  assert.ok(erroredRow(doc, "e1"), "a retried job that fails again returns to Needs attention");
}

// When the retried job finishes, the rail refreshes and the take appears as a
// saved session.
async function retryThenDone() {
  const server = new FakeServer({ items: [], errored: [erroredJob("e1")] });
  server.handlers.push(async (method, path) => {
    if (method === "POST" && path === "/api/v1/jobs/e1/analyze") return jsonResponse({ job_id: "e1" }, 202);
    if (method === "GET" && path === "/api/v1/jobs/e1") return operationError(404, "NOT_FOUND", "gone");
    return undefined;
  });
  const { doc, sources } = await boot(server);
  erroredRow(doc, "e1").querySelector(".lib-row-retry").click();
  await drain();
  const source = sources.find((s) => s.url.includes("/jobs/e1/events"));
  server.library = { items: [summary("e1", "2026-06-01T10:00:00Z")], errored: [] };
  source.emit("done", JSON.stringify({ job_id: "e1" }));
  await drain();
  assert.ok(libRow(doc, "e1"), "a finished retry shows up as a saved session in the rail");
  assert.strictEqual(erroredRow(doc, "e1"), null);
}

// A 409 saying the job is already on its way is not a failure: the row drops
// and the job is watched. A 409 saying it already finished drops the row and
// refreshes the rail without watching.
async function retryBenignConflicts() {
  for (const [status, watches] of [["queued", true], ["analyzing", true], ["transcribing", true], ["done", false]]) {
    const server = new FakeServer({ items: [], errored: [erroredJob("e1")] });
    server.handlers.push(async (method, path) => {
      if (method === "POST" && path === "/api/v1/jobs/e1/analyze") {
        return operationError(409, "CONFLICT", "Job is not errored", { status });
      }
      return undefined;
    });
    const { doc, sources } = await boot(server);
    // The conflict means the server no longer lists the job as errored.
    server.library = { items: [], errored: [] };
    const listsBefore = server.count("GET", "/api/v1/sessions");
    erroredRow(doc, "e1").querySelector(".lib-row-retry").click();
    await drain();
    assert.strictEqual(erroredRow(doc, "e1"), null, `a ${status} conflict drops the row`);
    assert.ok(!statusIsError(doc), `a ${status} conflict is not reported as a failure`);
    const watched = sources.some((s) => s.url.includes("/jobs/e1/events"));
    assert.strictEqual(watched, watches, `a ${status} conflict ${watches ? "watches" : "does not watch"} the job`);
    if (!watches) {
      assert.ok(server.count("GET", "/api/v1/sessions") > listsBefore, "an already-done job refreshes the rail");
    }
  }
}

// A real refusal keeps the row, re-enables its controls, and reports the
// reason; an auth refusal reports the shared access-key guidance.
async function retryFailures() {
  const cases = [
    [operationError(409, "CONFLICT", "Job is not retryable", { status: "error" }), "Job is not retryable"],
    [operationError(401, "UNAUTHORIZED", "Unauthorized"), authErrorMessage(401)],
  ];
  for (const [response, reason] of cases) {
    const server = new FakeServer({ items: [], errored: [erroredJob("e1")] });
    server.handlers.push(async (method, path) => {
      if (method === "POST" && path === "/api/v1/jobs/e1/analyze") return response.clone();
      return undefined;
    });
    const { doc } = await boot(server);
    erroredRow(doc, "e1").querySelector(".lib-row-retry").click();
    await drain();
    assert.ok(erroredRow(doc, "e1"), "a refused retry keeps the row");
    assert.ok(!erroredRow(doc, "e1").querySelector(".lib-row-retry").disabled, "the row's controls re-enable");
    assert.ok(statusIsError(doc), "the refusal is reported as an error");
    assert.ok(statusText(doc).includes(reason), `the status carries the reason: ${statusText(doc)}`);
    erroredRow(doc, "e1").querySelector(".lib-row-retry").click();
    await drain();
    assert.strictEqual(server.count("POST", "/api/v1/jobs/e1/analyze"), 2, "the row can be retried again");
  }
}

// The rail's Compare button deep-links to #analyze/<a>/vs/<b>; the route opens
// the compare view from one fetch per take, and the view carries each take's
// stored contour. Deleting one of the two takes tears the view down.
async function compareFromRailThenDeleteHalf() {
  const server = new FakeServer(TWO);
  const { window, doc, canvasCalls } = await boot(server);
  const button = Array.from(doc.querySelectorAll("#studio-library .lib-compare-slot button"))[0];
  assert.ok(button, "two takes offer a Compare button");
  button.click();
  await drain();
  const pair = compareLogic.parseCompareArg(window.location.hash.replace(/^#analyze\//, ""));
  assert.ok(pair, `the Compare button routes to a compare deep link (${window.location.hash})`);
  assert.deepStrictEqual([pair.aId, pair.bId].sort(), ["s1", "s2"]);
  assert.ok(doc.getElementById("studio-compare"), "the compare view mounts");
  assert.strictEqual(server.count("GET", "/api/v1/sessions/s1"), 1, "one fetch per take");
  assert.strictEqual(server.count("GET", "/api/v1/sessions/s2"), 1, "one fetch per take");
  assert.deepStrictEqual(pressedRows(doc), [], "no single session is marked open during compare");

  const overlayButton = doc.querySelector('#studio-compare [aria-controls="cmp-overlay-panel"]');
  const before = canvasCalls.lineTo || 0;
  const textsBefore = canvasCalls.texts.length;
  overlayButton.click();
  await drain();
  assert.ok((canvasCalls.lineTo || 0) > before, "the overlay draws");
  // Pitch-axis ticks (resonance ticks sit above 1000 Hz here): the axis must
  // reach down to the stored reference ranges (lowest 90 Hz) and up to the
  // stored contour (peak 320 Hz, above every range).
  const ticks = canvasCalls.texts.slice(textsBefore).map(Number).filter((n) => Number.isFinite(n) && n < 1000);
  assert.ok(ticks.some((t) => t <= 100), `the pitch axis spans the stored reference ranges: ${ticks}`);
  assert.ok(ticks.some((t) => t >= 300), `the pitch axis spans the stored contour: ${ticks}`);

  libRow(doc, pair.aId).querySelector(".lib-row-del").click();
  await drain();
  assert.strictEqual(doc.getElementById("studio-compare"), null, "deleting a compared take closes compare");
  assert.strictEqual(window.location.hash, "#analyze", "the dangling compare link is dropped");
  assert.ok(!statusIsError(doc), "the surface does not report an error");
}

// Leaving the compare route tears the view down; a plain #analyze/<id> after
// it opens a single session.
async function compareRouteAway() {
  const server = new FakeServer(TWO);
  const { window, doc } = await boot(server);
  await setHash(window, compareLogic.compareArg("s2", "s1"));
  assert.ok(doc.getElementById("studio-compare"), "the compare deep link opens compare");
  await setHash(window, "home");
  assert.strictEqual(doc.getElementById("studio-compare"), null, "leaving the route tears compare down");
  await setHash(window, "analyze/s2");
  assert.strictEqual(doc.getElementById("studio-compare"), null);
  assert.deepStrictEqual(pressedRows(doc), ["s2"], "a plain session link opens that session");
}

// Route changes and session loads share one load generation: only a real
// supersession cancels an in-flight load.
async function loadGenerations() {
  // A bare route change with no compare open must not cancel a pending load.
  let server = new FakeServer(TWO);
  let booted = await boot(server);
  server.hold("s1");
  await setHash(booted.window, "analyze/s1");
  await setHash(booted.window, "home");
  server.release("s1");
  await drain();
  assert.deepStrictEqual(pressedRows(booted.doc), ["s1"], "a bare route change keeps the pending load");

  // A -> B -> A before B resolves: B's late response must not replace A.
  server = new FakeServer(TWO);
  booted = await boot(server);
  await setHash(booted.window, "analyze/s1");
  server.hold("s2");
  await setHash(booted.window, "analyze/s2");
  await setHash(booted.window, "analyze/s1");
  server.release("s2");
  await drain();
  assert.deepStrictEqual(pressedRows(booted.doc), ["s1"], "returning to the open session cancels the pending one");

  // Opening compare supersedes a pending single-session load.
  server = new FakeServer(TWO);
  booted = await boot(server);
  server.hold("s1");
  await setHash(booted.window, "analyze/s1");
  await setHash(booted.window, compareLogic.compareArg("s2", "s1"));
  server.release("s1");
  await drain();
  assert.ok(booted.doc.getElementById("studio-compare"), "compare stays open");
  assert.deepStrictEqual(pressedRows(booted.doc), [], "the superseded session does not load");
}


function rail(doc) {
  return doc.getElementById("studio-library");
}
function railRows(doc) {
  return Array.from(rail(doc).querySelectorAll(".lib-row[data-session-id]"))
    .map((r) => r.getAttribute("data-session-id"));
}
function compareButton(doc) {
  return rail(doc).querySelector(".lib-compare-slot button");
}
function storageEntries(window) {
  const entries = {};
  for (let i = 0; i < window.localStorage.length; i += 1) {
    const key = window.localStorage.key(i);
    entries[key] = window.localStorage.getItem(key);
  }
  return entries;
}

// Rail rows use Home's recording-card wording (the shared recordings-format
// module): name, then date · duration · median pitch; a live take reads as a
// live session. Each row's delete control names its row for screen readers.
async function railRowsReadLikeHome() {
  const live = { ...summary("live1", "2026-06-03T09:30:00Z"), filename: "realtime-session.wav", duration_seconds: 75.4, headlines: { f0: 201.6 } };
  const plain = { ...summary("s1", "2026-06-02T10:00:00Z"), label: "Morning glide", headlines: {} };
  const server = new FakeServer({ items: [live, plain] });
  const { doc } = await boot(server);
  for (const session of [live, plain]) {
    const row = rail(doc).querySelector(`.lib-row[data-session-id="${session.id}"]`);
    const [nameEl, metaEl] = row.querySelectorAll(".lib-row-main span");
    const name = recFormat.displayName(session);
    const meta = [
      recFormat.dateLabel(session.timestamp),
      recFormat.clock(session.duration_seconds),
      recFormat.medianHz(session.headlines.f0),
    ].filter(Boolean).join(" · ");
    assert.strictEqual(nameEl.textContent, name, "the row name matches Home's wording");
    assert.strictEqual(metaEl.textContent, meta, "the row meta matches Home's wording");
    const del = row.querySelector(".lib-row-del");
    assert.ok(del.getAttribute("aria-label").includes(name), "the delete control names its row");
  }
  assert.strictEqual(recFormat.displayName(live), "Live session", "fixture sanity: a live take");
}

// Hiding the rail folds it to one re-opener that announces its state; the
// choice survives a reload on the same device; storage that throws leaves the
// rail visible.
async function railCollapse() {
  const server = new FakeServer(TWO);
  const first = await boot(server);
  const hide = rail(first.doc).querySelector('button[aria-expanded="true"]');
  assert.ok(hide, "the open rail has a collapse toggle that reports expanded");
  hide.click();
  await drain();
  assert.ok(rail(first.doc).classList.contains("collapsed"), "the rail collapses");
  assert.deepStrictEqual(railRows(first.doc), [], "a collapsed rail shows no rows");
  const buttons = rail(first.doc).querySelectorAll("button");
  assert.strictEqual(buttons.length, 1, "a collapsed rail is a single re-opener");
  assert.strictEqual(buttons[0].getAttribute("aria-expanded"), "false", "the re-opener reports collapsed");

  const reloaded = await boot(new FakeServer(TWO), storageEntries(first.window));
  assert.ok(rail(reloaded.doc).classList.contains("collapsed"), "the collapse survives a reload");
  rail(reloaded.doc).querySelector('button[aria-expanded="false"]').click();
  await drain();
  assert.ok(!rail(reloaded.doc).classList.contains("collapsed"), "the re-opener expands the rail");
  assert.deepStrictEqual(railRows(reloaded.doc), ["s1", "s2"], "the rows come back");

  const again = await boot(new FakeServer(TWO), storageEntries(reloaded.window));
  assert.ok(!rail(again.doc).classList.contains("collapsed"), "expanding is remembered too");

  const privateMode = await boot(new FakeServer(TWO), "throws");
  assert.ok(!rail(privateMode.doc).classList.contains("collapsed"), "throwing storage defaults to visible");
  assert.deepStrictEqual(railRows(privateMode.doc), ["s1", "s2"]);
  rail(privateMode.doc).querySelector('button[aria-expanded="true"]').click();
  await drain();
  assert.ok(rail(privateMode.doc).classList.contains("collapsed"), "collapsing still works without storage");
}

// A failed first load shows an error with a Retry, never the empty-library
// message; Retry loads the list once the server answers.
async function railFirstLoadFailure() {
  const empty = await boot(new FakeServer({ items: [] }));
  const emptyText = rail(empty.doc).textContent;

  const server = new FakeServer(new Error("network down"));
  const { doc } = await boot(server);
  assert.deepStrictEqual(railRows(doc), []);
  assert.notStrictEqual(rail(doc).textContent, emptyText, "a failed load does not read as an empty library");
  const retry = Array.from(rail(doc).querySelectorAll("button")).find((b) => !b.hasAttribute("aria-expanded"));
  assert.ok(retry, "a failed first load offers Retry");
  server.library = TWO;
  retry.click();
  await drain();
  assert.deepStrictEqual(railRows(doc), ["s1", "s2"], "Retry loads the library");
}

// The Compare button appears only when compare-logic finds a real pair for the
// open (or newest) take, and a selection change updates it without rebuilding
// the rows, so keyboard focus stays on the clicked row.
async function railCompareGating() {
  const single = await boot(new FakeServer({ items: [summary("s1", "2026-06-02T10:00:00Z")] }));
  assert.strictEqual(compareButton(single.doc), null, "one take offers no Compare");

  const sessions = [summary("s1", "2026-06-02T10:00:00Z"), summary("s2", "2026-06-01T10:00:00Z")];
  const server = new FakeServer({ items: sessions });
  const { window, doc } = await boot(server);
  assert.ok(compareButton(doc), "two takes offer Compare");
  assert.ok(compareLogic.suggestPair(sessions, null), "fixture sanity: the newest take has a pair");
  assert.strictEqual(compareLogic.suggestPair(sessions, "s2"), null, "fixture sanity: the oldest take has none");

  const oldest = rail(doc).querySelector('.lib-row[data-session-id="s2"] .lib-row-main');
  oldest.focus();
  oldest.click();
  await drain();
  assert.deepStrictEqual(pressedRows(doc), ["s2"]);
  assert.strictEqual(compareButton(doc), null, "opening the oldest take removes Compare");
  assert.strictEqual(doc.activeElement, oldest, "the clicked row keeps keyboard focus");
  assert.ok(oldest.isConnected, "the row was not rebuilt");

  const newest = rail(doc).querySelector('.lib-row[data-session-id="s1"] .lib-row-main');
  newest.click();
  await drain();
  assert.ok(compareButton(doc), "opening the newest take offers Compare again");
  compareButton(doc).click();
  await drain();
  const expected = compareLogic.suggestPair(sessions, "s1");
  assert.strictEqual(window.location.hash, "#" + compareLogic.compareArg(expected.aId, expected.bId),
    "Compare routes to the suggested pair for the open take");
}

// ── app.ts shell wiring ─────────────────────────────────────────────────────

function hidden(element) {
  for (let node = element; node && node.nodeType === 1; node = node.parentElement) {
    if (node.hidden || node.classList.contains("hidden") || node.style.display === "none") return true;
  }
  return false;
}

// #analyze alone shows the library default state; a session loads only when
// the route names one. Customize shows on Home only. Closing a session drops
// the deep link without adding a history entry.
async function routesAndCustomize() {
  const server = new FakeServer(TWO);
  const { window, doc } = await boot(server);
  const customize = doc.getElementById("header-customize-btn");
  assert.strictEqual(server.count("GET", "/api/v1/sessions/s1") + server.count("GET", "/api/v1/sessions/s2"), 0,
    "#analyze alone loads no session");
  assert.ok(!hidden(doc.getElementById("empty-state")), "the default state shows");
  assert.ok(hidden(customize), "Customize is hidden on Studio");

  await setHash(window, "analyze/s1");
  assert.strictEqual(server.count("GET", "/api/v1/sessions/s1"), 1);
  assert.ok(!hidden(doc.getElementById("main-content")), "the session renders");
  const entries = window.history.length;
  doc.getElementById("close-session-btn").click();
  await drain();
  assert.strictEqual(window.location.hash, "#analyze");
  assert.strictEqual(window.history.length, entries, "closing adds no history entry");
  assert.ok(hidden(doc.getElementById("main-content")), "closing hides the session");
  assert.ok(!hidden(doc.getElementById("empty-state")), "closing shows the default state");

  await setHash(window, "home");
  assert.ok(!hidden(customize), "Customize shows on Home");
  await setHash(window, "practice");
  assert.ok(hidden(customize), "Customize is hidden on Practice");
}

// A session added on another surface in this tab (a backup import in
// Settings) shows in the rail on returning to Studio. Moving between sessions
// inside Studio does not reload the list.
async function railReloadsOnReturn() {
  const server = new FakeServer({ items: [summary("s2", "2026-06-01T10:00:00Z")] });
  const { window, doc } = await boot(server);
  assert.ok(libRow(doc, "s2"));
  assert.ok(!libRow(doc, "s1"));

  await setHash(window, "settings");
  server.library = TWO;
  await setHash(window, "analyze");
  assert.ok(libRow(doc, "s1"), "the imported session shows on returning to Studio");

  const lists = server.count("GET", "/api/v1/sessions");
  libRow(doc, "s1").querySelector(".lib-row-main").click();
  await drain();
  assert.strictEqual(window.location.hash, "#analyze/s1");
  assert.strictEqual(server.count("GET", "/api/v1/sessions"), lists, "opening a session keeps the loaded list");
}

// A reload that finds the same sessions keeps the rows, so the row the reader focused
// keeps focus.
async function railKeepsFocusOnSameList() {
  const server = new FakeServer(TWO);
  const { window, doc } = await boot(server);
  libRow(doc, "s1").querySelector(".lib-row-main").focus();

  const lists = server.count("GET", "/api/v1/sessions");
  await setHash(window, "settings");
  await setHash(window, "analyze");
  assert.ok(server.count("GET", "/api/v1/sessions") > lists, "returning to Studio reloads the library");
  assert.strictEqual(doc.activeElement?.closest(".lib-row")?.getAttribute("data-session-id"), "s1",
    "the focused row keeps focus");
}

// Back from #analyze/<id> to #analyze closes the report, as the Close button does. An upload
// while a report is open closes it and follows the new job.
async function backClosesReport() {
  const server = new FakeServer(TWO);
  server.handlers.push(async (method, path) => {
    if (method === "POST" && path === "/api/v1/jobs") return jsonResponse({ job_id: "up1" });
    return undefined;
  });
  const { window, doc, sources } = await boot(server);
  libRow(doc, "s1").querySelector(".lib-row-main").click();
  await drain();
  assert.ok(!hidden(doc.getElementById("main-content")), "the row opens its report");

  window.history.back();
  await drain();
  assert.strictEqual(window.location.hash, "#analyze");
  assert.ok(hidden(doc.getElementById("main-content")), "Back hides the report");
  assert.ok(!hidden(doc.getElementById("empty-state")), "Back shows the library's default state");
  assert.deepStrictEqual(pressedRows(doc), [], "Back clears the active row");

  await setHash(window, "analyze/s2");
  assert.deepStrictEqual(pressedRows(doc), ["s2"], "a session opens again after Back");
  chooseFile(window, doc.getElementById("file-input"), "take.wav");
  await drain();
  assert.strictEqual(window.location.hash, "#analyze", "the upload drops the open session's link");
  assert.deepStrictEqual(pressedRows(doc), [], "the upload closes the open session");
  assert.deepStrictEqual(sources.map((s) => s.url), ["/api/v1/jobs/up1/events"], "the upload's job is followed");
  assert.strictEqual(statusText(doc), "Recording saved. Waiting for the analyzer to start…");
  assert.ok(!hidden(doc.getElementById("loading-bar")), "the upload shows its progress bar");
}

// A report leads with the three headline numbers; every other reading sits
// in one "All metrics" disclosure after them, closed until the viewer opens
// it. The viewer's choice survives a reload on the same device; storage that
// throws leaves the list closed and still openable.
async function reportHierarchy() {
  const fullReport = (server) => server.handlers.push(async (method, path) => (method === "GET" && path === "/api/v1/sessions/s1"
    ? jsonResponse({ ...sessionPayload("s1"), result: FULL_RESULT })
    : undefined));
  const open = async (storage) => {
    const server = new FakeServer(TWO);
    fullReport(server);
    const booted = await boot(server, storage, "analyze/s1");
    return { ...booted, more: booted.doc.getElementById("studio-all-metrics") };
  };

  const first = await open({});
  const { doc, more } = first;
  assert.ok(more, "the report has an All metrics disclosure");
  assert.strictEqual(more.open, false, "the full metric list starts closed");
  const cells = more.querySelectorAll('[data-block="patch_bay"] .cell');
  assert.ok(cells.length > 0, "the disclosure holds the metric bays");
  assert.ok(!doc.getElementById("studio-bays").querySelector('[data-block="patch_bay"]:not(#studio-all-metrics *)'),
    "no metric bay sits outside the disclosure");
  assert.ok(more.querySelector("summary").textContent.includes(String(cells.length)),
    "the disclosure says how many readings it holds");
  const top = doc.getElementById("studio-top");
  for (const headline of HEADLINE_METRICS) {
    const label = Array.from(top.querySelectorAll(".kicker")).find((k) => k.textContent === headline.label);
    assert.ok(label, `${headline.label} is a headline number`);
    assert.ok(label.compareDocumentPosition(more) & first.window.Node.DOCUMENT_POSITION_FOLLOWING,
      `${headline.label} comes before the full metric list`);
  }

  more.open = true;
  await drain();
  const reopened = await open(storageEntries(first.window));
  assert.strictEqual(reopened.more.open, true, "an opened list stays open after a reload");
  reopened.more.open = false;
  await drain();
  const closed = await open(storageEntries(reopened.window));
  assert.strictEqual(closed.more.open, false, "closing it is remembered too");

  const privateMode = await open("throws");
  assert.strictEqual(privateMode.more.open, false, "throwing storage leaves the list closed");
  privateMode.more.open = true;
  await drain();
  assert.strictEqual(privateMode.more.open, true, "the list still opens without storage");
}

// A page opened at #analyze/<id> loads that session once.
async function deepLinkBoot() {
  const server = new FakeServer(TWO);
  const { doc } = await boot(server, {}, "analyze/s1");
  assert.strictEqual(server.count("GET", "/api/v1/sessions/s1"), 1);
  assert.strictEqual(doc.getElementById("transport-title").textContent, "s1.wav");
  assert.deepStrictEqual(pressedRows(doc), ["s1"]);
}

// A load that resolves after the user closed the session does not paint.
async function closeCancelsPendingLoad() {
  const server = new FakeServer(TWO);
  const { window, doc } = await boot(server);
  server.hold("s1");
  await setHash(window, "analyze/s1");
  doc.getElementById("close-session-btn").click();
  await drain();
  server.release("s1");
  await drain();
  assert.strictEqual(window.location.hash, "#analyze");
  assert.ok(hidden(doc.getElementById("main-content")), "the late session stays hidden");
  assert.notStrictEqual(doc.getElementById("transport-title").textContent, "s1.wav");
  assert.deepStrictEqual(pressedRows(doc), []);
}

// Phrase-consistency chips render with a banded result and clear on close.
async function phraseChips() {
  const server = new FakeServer(TWO);
  server.handlers.push(async (method, path) => {
    if (method !== "GET" || path !== "/api/v1/sessions/s1") return undefined;
    const contour = [[0, 200], [0.01, 200], [0.02, 150], [0.03, 140], [2, 200], [2.01, 210]];
    return jsonResponse({
      ...sessionPayload("s1"),
      result: {
        ...RESULT,
        timeline: { ...RESULT.timeline, pitch_contour: contour },
        targets: { pitch: { low: 165, high: 255 } },
      },
    });
  });
  const { window, doc } = await boot(server);
  await setHash(window, "analyze/s1");
  const card = doc.getElementById("phrase-consistency-card");
  assert.ok(card, "the chips render for a result with a target band");
  assert.strictEqual(card.querySelectorAll(".pc-chip").length, 2);
  doc.getElementById("close-session-btn").click();
  await drain();
  assert.strictEqual(doc.getElementById("phrase-consistency-card"), null, "closing clears the chips");
}

function chooseFile(window, input, name) {
  const file = new window.File(["RIFF"], name, { type: "audio/wav" });
  Object.defineProperty(input, "files", { value: [file], configurable: true });
  input.dispatchEvent(new window.Event("change", { bubbles: true }));
}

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
  assert.strictEqual(window.location.hash, "#analyze", "an upload opens Studio");
  assert.deepStrictEqual(server.bodies("POST", "/api/v1/jobs"),
    [{ pitch_floor: "90", pitch_ceiling: "400", file: "take.wav" }]);
  assert.deepStrictEqual(sources.map((s) => s.url), ["/api/v1/jobs/up1/events"]);
  assert.strictEqual(statusText(doc), "Recording saved. Waiting for the analyzer to start…");

  // The engine's phase and message never reach the screen.
  sources[0].emit("progress", JSON.stringify({
    phase: "analyzing", fraction: 0.7, message: "Extracting pitch, formants, HNR...", filename: "take.wav",
  }));
  await drain();
  assert.strictEqual(statusText(doc), "Analyzing the recording…");

  sources[0].emit("error", undefined);
  await drain();
  assert.strictEqual(statusText(doc), "Connection interrupted. Reconnecting...");
  assert.strictEqual(sources[0].closed, false, "a transient drop keeps the stream");

  sources[0].emit("done", JSON.stringify({ job_id: "up1" }));
  await drain();
  assert.strictEqual(server.count("GET", "/api/v1/jobs/up1"), 1, "the finished job loads");
  assert.strictEqual(statusText(doc), "Analysis finished.");
  assert.strictEqual(doc.getElementById("transport-title").textContent, "take.wav");
  assert.deepStrictEqual(homeReloads, ["reload"], "a finished analysis reloads Home's lists");

  doc.getElementById("reanalyze-btn").click();
  await drain();
  assert.deepStrictEqual(server.bodies("POST", "/api/v1/sessions/up1/jobs"),
    [{ pitch_floor: "90", pitch_ceiling: "400" }]);
  assert.strictEqual(sources.at(-1).url, "/api/v1/jobs/up2/events");
}

function dropFiles(window, names) {
  const files = names.map((name) => new window.File(["RIFF"], name, { type: "audio/wav" }));
  const event = new window.Event("drop", { bubbles: true, cancelable: true });
  Object.defineProperty(event, "dataTransfer", { value: { files } });
  window.document.dispatchEvent(event);
}

function jobRowNames(doc) {
  return [...doc.querySelectorAll("#studio-library .lib-row-job")].map((row) => row.querySelector(".font-600").textContent);
}

function libraryNotice(doc) {
  return doc.querySelector("#studio-library [data-list-notice]");
}

// Several files dropped on Studio, or chosen in its picker, start one analysis
// each: every file is a row in the library and no report opens. When the last
// one finishes, the library sums the batch up and Try again runs the failed
// file again. One dropped file still opens its report.
async function uploadSeveralFiles() {
  const server = new FakeServer(TWO);
  server.handlers.push(async (method, path, init) => {
    if (method === "POST" && path === "/api/v1/jobs") {
      return jsonResponse({ job_id: init.body.get("file").name.replace(".wav", "") });
    }
    if (method === "POST" && path === "/api/v1/jobs/b/analyze") return jsonResponse({ job_id: "b" });
    if (method === "GET" && path === "/api/v1/jobs/solo") {
      return jsonResponse({ id: "solo", status: "done", filename: "solo.wav", result: RESULT });
    }
    return undefined;
  });
  const { window, doc, sources } = await boot(server);
  assert.ok(doc.getElementById("file-input").multiple, "the picker accepts several files");

  dropFiles(window, ["a.wav", "b.wav", "c.wav"]);
  await drain();
  assert.strictEqual(server.count("POST", "/api/v1/jobs"), 3);
  assert.deepStrictEqual(jobRowNames(doc), ["a.wav", "b.wav", "c.wav"]);
  assert.deepStrictEqual(sources.map((s) => s.url),
    ["/api/v1/jobs/a/events", "/api/v1/jobs/b/events", "/api/v1/jobs/c/events"]);
  assert.strictEqual(window.location.hash, "#analyze", "no report opens for a batch");

  sources[0].emit("done", JSON.stringify({ job_id: "a" }));
  sources[1].emit("error", JSON.stringify({ code: "job_not_complete", message: "Analysis failed" }));
  await drain();
  assert.ok(!libraryNotice(doc).classList.contains("is-shown"), "no summary while a file is still analyzing");
  sources[2].emit("done", JSON.stringify({ job_id: "c" }));
  await drain();
  assert.strictEqual(server.count("GET", "/api/v1/jobs/a") + server.count("GET", "/api/v1/jobs/c"), 0,
    "a batch's finished files do not open");
  assert.deepStrictEqual(jobRowNames(doc), []);
  assert.ok(erroredRow(doc, "b"), "the failed file is a row");
  const notice = libraryNotice(doc);
  assert.strictEqual(notice.querySelector(".list-notice-text").textContent, "2 of 3 analyzed. 1 couldn't finish.");
  const actions = [...notice.querySelectorAll(".list-notice-action")].map((b) => b.textContent);
  assert.deepStrictEqual(actions, ["Show", "Try again"]);

  notice.querySelector(".list-notice-action").click();
  assert.strictEqual(doc.activeElement, erroredRow(doc, "b").querySelector(".lib-row-retry"), "Show focuses the row's Try again");

  [...notice.querySelectorAll(".list-notice-action")].find((b) => b.textContent === "Try again").click();
  await drain();
  assert.strictEqual(server.count("POST", "/api/v1/jobs/b/analyze"), 1, "Try again runs the failed file again");
  assert.ok(!libraryNotice(doc).classList.contains("is-shown"), "Try again dismisses the summary");
  assert.deepStrictEqual(jobRowNames(doc), ["b.wav"]);
  assert.strictEqual(sources.at(-1).url, "/api/v1/jobs/b/events");

  const input = doc.getElementById("file-input");
  const picked = ["d.wav", "e.wav"].map((name) => new window.File(["RIFF"], name, { type: "audio/wav" }));
  Object.defineProperty(input, "files", { value: picked, configurable: true });
  input.dispatchEvent(new window.Event("change", { bubbles: true }));
  await drain();
  assert.deepStrictEqual(jobRowNames(doc), ["b.wav", "d.wav", "e.wav"], "picked files are rows too");

  dropFiles(window, ["solo.wav"]);
  await drain();
  assert.deepStrictEqual(jobRowNames(doc), ["b.wav", "d.wav", "e.wav"], "one file is not a library row");
  assert.strictEqual(sources.at(-1).url, "/api/v1/jobs/solo/events");
  sources.at(-1).emit("done", JSON.stringify({ job_id: "solo" }));
  await drain();
  assert.strictEqual(server.count("GET", "/api/v1/jobs/solo"), 1, "one file opens its report");
  assert.strictEqual(doc.getElementById("transport-title").textContent, "solo.wav");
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
  await setHash(window, "analyze/s1");
  window.vaTestModules.installDevice({ runtimeDownloadSize: async () => 22_400_000 });
  const notice = () => doc.querySelector('[aria-label="Analysis runtime download"]');
  const answer = async (label) => {
    [...notice().querySelectorAll("button")].find((b) => b.textContent === label).click();
    await drain();
  };

  doc.getElementById("reanalyze-btn").click();
  await drain();
  assert.ok(notice(), "a re-run asks first");
  assert.strictEqual(notice().previousElementSibling, doc.getElementById("studio-status"));
  await answer("Not now");
  assert.strictEqual(server.count("POST", "/api/v1/sessions/s1/jobs"), 0, "a declined re-run starts no job");

  chooseFile(window, doc.getElementById("file-input"), "take.wav");
  await drain();
  assert.ok(notice(), "an upload asks first");
  assert.strictEqual(window.location.hash, "#analyze/s1", "the open report stays open while Studio asks");
  assert.deepStrictEqual(pressedRows(doc), ["s1"]);
  await answer("Not now");
  assert.strictEqual(notice(), null);
  assert.strictEqual(window.location.hash, "#analyze/s1", "a declined upload keeps the open report");
  assert.deepStrictEqual(pressedRows(doc), ["s1"]);
  assert.strictEqual(server.count("POST", "/api/v1/jobs"), 0, "a declined upload saves nothing");

  chooseFile(window, doc.getElementById("file-input"), "take.wav");
  await drain();
  await answer("Download and analyze");
  assert.strictEqual(server.count("POST", "/api/v1/jobs"), 1, "the agreed upload is saved");
  assert.strictEqual(window.location.hash, "#analyze", "the upload replaces the open report");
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
  const region = (name) => doc.querySelector(`[aria-label="${name}"]`);
  const button = (name, label) => [...region(name).querySelectorAll("button")].find((b) => b.textContent === label);

  libRow(doc, "s1").querySelector(".lib-row-main").click();
  await drain();
  assert.ok(pane.contains(region("Analysis runtime download")), "opening a report asks in the detail pane");
  assert.ok(button("Analysis runtime download", "Download and open"));
  assert.strictEqual(server.count("GET", "/api/v1/sessions/s1"), 0, "the report is not fetched before the answer");
  assert.strictEqual(doc.getElementById("empty-state").style.display, "none");

  // Back while the question waits restores the empty state; opening the report again asks again.
  await setHash(window, "analyze");
  assert.strictEqual(region("Analysis runtime download"), null);
  assert.strictEqual(doc.getElementById("empty-state").style.display, "");
  libRow(doc, "s1").querySelector(".lib-row-main").click();
  await drain();
  assert.ok(pane.contains(region("Analysis runtime download")), "the waiting question shows again");
  assert.strictEqual(doc.activeElement, button("Analysis runtime download", "Download and open"));

  button("Analysis runtime download", "Not now").click();
  await drain();
  assert.strictEqual(region("Analysis runtime download"), null);
  assert.ok(pane.contains(region("Report not opened")), "the pane says the report is not open");
  assert.match(region("Report not opened").textContent, /needs the analysis runtime/);
  assert.strictEqual(server.count("GET", "/api/v1/sessions/s1"), 0, "a declined open fetches nothing");
  assert.ok(doc.getElementById("player-bar").classList.contains("hidden"));
  assert.ok(libRow(doc, "s2"), "the library stays");

  // Another row asks again, in place of the declined message.
  libRow(doc, "s2").querySelector(".lib-row-main").click();
  await drain();
  assert.strictEqual(window.location.hash, "#analyze/s2");
  assert.strictEqual(region("Report not opened"), null);
  assert.ok(pane.contains(region("Analysis runtime download")));
  button("Analysis runtime download", "Not now").click();
  await drain();

  button("Report not opened", "Ask again").click();
  await drain();
  button("Analysis runtime download", "Download and open").click();
  await drain();
  assert.strictEqual(server.count("GET", "/api/v1/sessions/s2"), 1, "the agreed report is fetched");
  assert.strictEqual(region("Report not opened"), null);
  assert.ok(!doc.getElementById("player-bar").classList.contains("hidden"), "the report shows");
  assert.deepStrictEqual(pressedRows(doc), ["s2"]);

  // The runtime installed: opening a report and a compare asks nothing.
  size = 0;
  await setHash(window, "analyze/s1");
  assert.strictEqual(region("Analysis runtime download"), null);
  assert.strictEqual(server.count("GET", "/api/v1/sessions/s1"), 1);
}

// A compare shows two saved reports, so it asks the same way; Ask again asks again.
async function compareAsksBeforeRuntimeDownload() {
  const server = new FakeServer(TWO);
  const { window, doc } = await boot(server);
  window.vaTestModules.installDevice({ runtimeDownloadSize: async () => 22_400_000 });
  const region = (name) => doc.querySelector(`[aria-label="${name}"]`);
  const button = (name, label) => [...region(name).querySelectorAll("button")].find((b) => b.textContent === label);

  await setHash(window, compareLogic.compareArg("s1", "s2"));
  assert.ok(button("Analysis runtime download", "Download and open"), "a compare asks first");
  button("Analysis runtime download", "Not now").click();
  await drain();
  assert.strictEqual(server.count("GET", "/api/v1/sessions/s1") + server.count("GET", "/api/v1/sessions/s2"), 0);
  button("Report not opened", "Ask again").click();
  await drain();
  button("Analysis runtime download", "Download and open").click();
  await drain();
  assert.strictEqual(server.count("GET", "/api/v1/sessions/s1"), 1);
  assert.strictEqual(server.count("GET", "/api/v1/sessions/s2"), 1);
  assert.strictEqual(region("Report not opened"), null);
  assert.strictEqual(statusText(doc), "Comparing takes.");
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
  const { window, doc, sources } = await boot(server);
  const retry = doc.getElementById("status-retry-btn");
  chooseFile(window, doc.getElementById("file-input"), "take.wav");
  await drain();
  sources[0].emit("error", JSON.stringify({ code: "job_not_complete", message: "Analysis failed: ValueError: bad" }));
  await drain();
  assert.match(statusText(doc), /^The analysis failed\. The recording is saved/);
  assert.ok(statusIsError(doc) && !retry.hidden, "a failed analysis offers Retry");
  assert.ok(doc.getElementById("loading-bar").classList.contains("hidden"), "the loading bar stops");

  retry.click();
  await drain();
  assert.strictEqual(server.count("POST", "/api/v1/jobs/up1/analyze"), 1, "Retry runs the job again");
  assert.deepStrictEqual(sources.map((s) => s.url), ["/api/v1/jobs/up1/events", "/api/v1/jobs/up1/events"]);
  sources[1].emit("progress", JSON.stringify({ phase: "queued", fraction: 0, message: "queued", filename: "take.wav" }));
  await drain();
  assert.strictEqual(statusText(doc), "Waiting for the analyzer to start…");
  assert.ok(!statusIsError(doc) && retry.hidden, "progress replaces the error and its Retry");

  sources[1].emit("error", JSON.stringify({ code: "INVALID_AUDIO", message: "Recording is empty and cannot be analyzed." }));
  await drain();
  assert.match(statusText(doc), /^This recording cannot be analyzed\./);
  assert.ok(statusIsError(doc) && retry.hidden, "a recording that cannot be analyzed gets no Retry");
  doc.getElementById("status-dismiss-btn").click();
  assert.ok(doc.getElementById("studio-status").hidden, "Dismiss clears the error");
}

// A live take's socket opens on the page's own origin.
async function liveSocketOrigin() {
  const { window, sockets } = await boot(new FakeServer(TWO));
  window.vaTestModules.application.startLive({ schema_version: "realtime-config-v1", model: "small" }, () => {});
  assert.deepStrictEqual(sockets.map((s) => s.url), ["ws://localhost/api/v1/realtime/ws"]);
}

// The report with whole-recording F1-F3 and target bands, so both sketches apply.
const SKETCH_RESULT = {
  ...FULL_RESULT,
  metrics: [...FULL_RESULT.metrics, {
    ...FULL_RESULT.metrics.find((m) => m.key === "f2_median"),
    key: "f3_median", label: "F3 median", value: 2700, formatted_value: "2700.0 Hz",
  }],
  targets: { pitch: { low: 165, high: 255 }, resonance: { low: 1175, high: 1600 } },
};

// A server whose config reports `klattwerk` and whose sketch route answers
// `sketch(kind)` (a Response, or undefined for a sketch of that kind).
function sketchServer(klattwerk, sketch = () => undefined) {
  const server = new FakeServer(TWO);
  server.handlers.push(async (method, path, init) => {
    if (method === "GET" && path === "/api/v1/sessions/s1") {
      return jsonResponse({ ...sessionPayload("s1"), result: SKETCH_RESULT });
    }
    if (method === "GET" && path === "/api/v1/config") {
      return jsonResponse({ ...defaultBootBodies().config, capabilities: { synthesis: { klattwerk } } });
    }
    if (method === "POST" && path === "/api/v1/synthesis/sketch") {
      const kind = requestBody(init.body).kind;
      return sketch(kind) || jsonResponse({ params: sketchParams(kind), wav_base64: "UklGRg==" });
    }
    return undefined;
  });
  return server;
}

// "Hear it" synthesizes each side on its first press, plays both through one
// audio element, frees the sketches when the report closes, and is absent
// where synthesis is not installed.
async function hearIt() {
  const absent = await boot(sketchServer(false), {}, "analyze/s1");
  const bare = absent.doc.getElementById("studio-sketch");
  assert.ok(absent.doc.getElementById("studio-bays").textContent, "the report rendered");
  assert.strictEqual(bare.childElementCount, 0, "no panel without the synthesizer");
  assert.ok(bare.classList.contains("hidden"));

  const server = sketchServer(true);
  const { window, doc } = await boot(server, {}, "analyze/s1");
  const urls = sketchObjectUrls(window);
  const panel = doc.getElementById("studio-sketch");
  assert.ok(!panel.classList.contains("hidden"), "the panel shows with the synthesizer");
  assert.strictEqual(panel.querySelector("h2").textContent, "Hear it");
  assert.ok(panel.textContent.includes("A synthetic sketch of your measurements, not your voice."));
  assert.ok(doc.getElementById("studio-top").compareDocumentPosition(panel) & window.Node.DOCUMENT_POSITION_FOLLOWING,
    "the panel follows the verdict");
  const toggles = Array.from(panel.querySelectorAll('[role="group"] button'));
  const pressed = () => toggles.map((b) => b.getAttribute("aria-pressed"));
  assert.deepStrictEqual(toggles.map((b) => b.textContent), ["This take", "Target"]);
  assert.deepStrictEqual(pressed(), ["false", "false"]);
  assert.strictEqual(panel.querySelectorAll("audio").length, 1, "one audio element plays both sides");
  const audio = panel.querySelector("audio");
  assert.strictEqual(audio.getAttribute("preload"), "none");
  assert.deepStrictEqual(sketchRow(panel, "f0"), ["Pitch (F0)", "182 Hz", "165–255 Hz"]);
  assert.deepStrictEqual(sketchRow(panel, "resonance"), ["Formant dispersion", "1078 Hz", "1175–1600 Hz"]);
  assert.strictEqual(panel.querySelector('tr[data-row="oq"]'), null, "source controls wait for a sketch");
  assert.strictEqual(server.count("POST", "/api/v1/synthesis/sketch"), 0, "nothing is synthesized before a press");

  toggles[0].click();
  await drain();
  assert.deepStrictEqual(server.bodies("POST", "/api/v1/synthesis/sketch"), [{ kind: "take", session_id: "s1" }]);
  assert.strictEqual(audio.getAttribute("src"), "blob:sketch-0");
  assert.deepStrictEqual(pressed(), ["true", "false"]);
  assert.deepStrictEqual(sketchRow(panel, "oq"), ["Open quotient", "0.62", "—"]);

  toggles[1].click();
  await drain();
  assert.deepStrictEqual(server.bodies("POST", "/api/v1/synthesis/sketch"),
    [{ kind: "take", session_id: "s1" }, { kind: "target" }]);
  assert.strictEqual(audio.getAttribute("src"), "blob:sketch-1");
  assert.deepStrictEqual(pressed(), ["false", "true"]);
  assert.deepStrictEqual(sketchRow(panel, "f1"), ["F1", "612 Hz", "694 Hz"]);
  assert.deepStrictEqual(sketchRow(panel, "tilt"), ["Spectral tilt", "6.0 dB", "0.0 dB"]);

  toggles[0].click();
  await drain();
  toggles[1].click();
  await drain();
  assert.strictEqual(server.count("POST", "/api/v1/synthesis/sketch"), 2, "each side is synthesized once");
  assert.strictEqual(audio.getAttribute("src"), "blob:sketch-1");

  // A take in Practice disables the controls and says why.
  const reason = Array.from(panel.querySelectorAll("p")).find((p) => p.textContent === "Stop the take first");
  assert.strictEqual(reason.hidden, true, "no reason shows without a take");
  window.vaTestModules.takeActivity.set(true);
  assert.ok(toggles.every((b) => b.disabled), "a running take disables the toggles");
  assert.strictEqual(reason.hidden, false, "and says why");
  window.vaTestModules.takeActivity.set(false);
  assert.ok(toggles.every((b) => !b.disabled));
  assert.strictEqual(reason.hidden, true);

  doc.getElementById("close-session-btn").click();
  await drain();
  assert.deepStrictEqual(urls.revoked.sort(), ["blob:sketch-0", "blob:sketch-1"], "closing frees both sketches");
  assert.strictEqual(panel.childElementCount, 0);
}

// A side the server cannot sketch drops out; the other side still plays.
async function hearItSideUnavailable() {
  const server = sketchServer(true, (kind) => (kind === "take"
    ? operationError(422, "sketch_unavailable", "Whole-recording F1-F3 are required")
    : undefined));
  const { window, doc } = await boot(server, {}, "analyze/s1");
  sketchObjectUrls(window);
  const panel = doc.getElementById("studio-sketch");
  const [take, target] = panel.querySelectorAll('[role="group"] button');
  take.click();
  await drain();
  assert.strictEqual(take.hidden, true, "the refused side is hidden");
  assert.strictEqual(target.hidden, false);
  assert.ok(!statusIsError(doc), "a refused side is not an error");
  target.click();
  await drain();
  assert.strictEqual(panel.querySelector("audio").getAttribute("src"), "blob:sketch-0");
}

const CASES = {
  "rail-rows-read-like-home": railRowsReadLikeHome,
  "rail-collapse": railCollapse,
  "rail-first-load-failure": railFirstLoadFailure,
  "rail-compare-gating": railCompareGating,
  "rail-reloads-on-return": railReloadsOnReturn,
  "select-and-close": selectAndClose,
  "delete-open-session": deleteOpenSession,
  "delete-errored": deleteErrored,
  "retry-then-fail-again": retryThenFailAgain,
  "retry-then-done": retryThenDone,
  "retry-benign-conflicts": retryBenignConflicts,
  "retry-failures": retryFailures,
  "compare-from-rail-then-delete-half": compareFromRailThenDeleteHalf,
  "compare-route-away": compareRouteAway,
  "load-generations": loadGenerations,
  "routes-and-customize": routesAndCustomize,
  "rail-keeps-focus-on-same-list": railKeepsFocusOnSameList,
  "back-closes-report": backClosesReport,
  "deep-link-boot": deepLinkBoot,
  "report-hierarchy": reportHierarchy,
  "close-cancels-pending-load": closeCancelsPendingLoad,
  "phrase-chips": phraseChips,
  "upload-follows-job-events": uploadFollowsJobEvents,
  "upload-several-files": uploadSeveralFiles,
  "job-failure-status": jobFailureStatus,
  "runtime-download-asks-first": runtimeDownloadAsksFirst,
  "report-asks-before-runtime-download": reportAsksBeforeRuntimeDownload,
  "compare-asks-before-runtime-download": compareAsksBeforeRuntimeDownload,
  "live-socket-origin": liveSocketOrigin,
  "hear-it": hearIt,
  "hear-it-side-unavailable": hearItSideUnavailable,
};

const name = process.argv[2];
if (!CASES[name]) {
  process.stderr.write(`usage: node studio_app.mjs <${Object.keys(CASES).join("|")}>\n`);
  process.exit(2);
}
CASES[name]()
  .then(() => {
    process.stdout.write("OK\n");
    process.exit(0);
  })
  .catch((err) => {
    process.stderr.write(`harness failed: ${err.stack || err.message}\n`);
    process.exit(1);
  });
