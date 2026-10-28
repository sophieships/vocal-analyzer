// jsdom harness for the Studio surface's app.ts wiring: the library page, the
// single-session reading, the errored-job Retry flows, the A/B
// compare view, and the shell around them (routes, uploads and job events,
// Whisper defaults, the live-take handoff), driven
// through the booted shell the way a user drives them (row clicks, hash
// routes, form input, confirm dialogs) against a controllable fetch.
//
// Usage: node studio_app.mjs <case>   (prints "OK" on success)
// Each case boots a fresh shell and self-asserts; see CASES at the bottom.
// Uploading several files at once is in studio_app_upload.mjs.
// Deleting behind the undo bar is in studio_app_delete.mjs.
// Following a job, its failure, the reading's states and the runtime question are in studio_app_states.mjs.
// The library's own states (empty, loading, search, weeks, rows) are in studio_library_states.mjs.

import { createRequire } from "node:module";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import assert from "node:assert";

import { exitOnUnhandledRejection } from "./app-shell.mjs";
import { defaultBootBodies, jsonResponse } from "./boot-fetch.mjs";
import { erroredJob, FULL_RESULT, RESULT, sessionPayload, summary } from "./studio_app_fixture.mjs";
import {
  FakeServer, TWO, boot, deleteRow, drain, erroredRow, libRow, operationError, openSessions, requestBody, runCase,
  setHash, notices, showsError, chooseFile, hidden, libraryPage,
} from "./studio_app_harness.mjs";
import { sketchObjectUrls, sketchParams, sketchRow } from "./studio_sketch_fixture.mjs";

exitOnUnhandledRejection();

const require = createRequire(import.meta.url);
const HERE = dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = resolve(HERE, "..", "..");
const { authErrorMessage } = require(resolve(REPO_ROOT, "web/app/shared/auth-fetch.ts"));
const compareLogic = require(resolve(REPO_ROOT, "web/app/studio/compare-logic.ts"));

// A row click opens that session in the detail pane and marks it active;
// closing the pane clears the mark.
async function selectAndClose() {
  const server = new FakeServer(TWO);
  const { window, doc } = await boot(server);
  assert.ok(libRow(doc, "s1"), "the library renders inside the booted Studio shell");

  libRow(doc, "s1").querySelector(".va-row__main").click();
  await drain();
  assert.strictEqual(window.location.hash, "#studio/s1", "a row click routes to the session");
  assert.strictEqual(server.count("GET", "/api/v1/sessions/s1"), 1, "the session is fetched");
  assert.deepStrictEqual(openSessions(doc), ["s1"], "the reading shows the loaded session");
  
  doc.querySelector(".va-header__back").click();
  await drain();
  assert.deepStrictEqual(openSessions(doc), [], "closing the reading returns to the library");
  assert.strictEqual(window.location.hash, "#studio", "closing drops the session deep link");
}

// Retry POSTs the analyze go-signal once (a double-click while the request is
// outstanding is ignored), drops the row, and watches the re-queued job. The
// library refreshes when the job fails again, so the take returns as a failed row.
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

  erroredRow(doc, "e1").querySelector(".va-row__retry").click();
  await drain();
  assert.ok(erroredRow(doc, "e1").querySelector(".va-row__retry").disabled, "Retry disables while in flight");
  assert.ok(erroredRow(doc, "e1").querySelector(".va-row__end").disabled, "⋯ disables while in flight");
  erroredRow(doc, "e1").querySelector(".va-row__retry").dispatchEvent(new doc.defaultView.Event("click"));
  await drain();
  openPost();
  await drain();
  assert.strictEqual(server.count("POST", "/api/v1/jobs/e1/analyze"), 1, "a double-click sends one POST");
  assert.strictEqual(erroredRow(doc, "e1"), null, "a successful retry drops the errored row");
  assert.deepStrictEqual(notices(doc), [["progress", "Analyzing e1.wav", "Waiting for the analyzer to start…", []]],
    "a successful retry follows the job");
  const source = sources.find((s) => s.url.includes("/jobs/e1/events"));
  assert.ok(source, "the retried job's progress stream is opened");

  const listsBefore = server.count("GET", "/api/v1/sessions");
  server.library = { items: [], errored: [erroredJob("e1")] };
  source.emit("error", JSON.stringify({ code: "ANALYSIS_FAILED", message: "boom again" }));
  await drain();
  assert.ok(server.count("GET", "/api/v1/sessions") > listsBefore, "a job error refreshes the library");
  assert.ok(erroredRow(doc, "e1"), "a retried job that fails again returns as a failed row");
}

// When the retried job finishes, the library refreshes and the take appears as a
// saved session.
async function retryThenDone() {
  const server = new FakeServer({ items: [], errored: [erroredJob("e1")] });
  server.handlers.push(async (method, path) => {
    if (method === "POST" && path === "/api/v1/jobs/e1/analyze") return jsonResponse({ job_id: "e1" }, 202);
    if (method === "GET" && path === "/api/v1/jobs/e1") return operationError(404, "NOT_FOUND", "gone");
    return undefined;
  });
  const { doc, sources } = await boot(server);
  erroredRow(doc, "e1").querySelector(".va-row__retry").click();
  await drain();
  const source = sources.find((s) => s.url.includes("/jobs/e1/events"));
  server.library = { items: [summary("e1", "2026-06-01T10:00:00Z")], errored: [] };
  source.emit("done", JSON.stringify({ job_id: "e1" }));
  await drain();
  assert.ok(libRow(doc, "e1"), "a finished retry shows up as a saved session in the library");
  assert.strictEqual(erroredRow(doc, "e1"), null);
}

// A 409 saying the job is already on its way is not a failure: the row drops
// and the job is watched. A 409 saying it already finished drops the row and
// refreshes the library without watching.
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
    erroredRow(doc, "e1").querySelector(".va-row__retry").click();
    await drain();
    assert.strictEqual(erroredRow(doc, "e1"), null, `a ${status} conflict drops the row`);
    assert.ok(!showsError(doc), `a ${status} conflict is not reported as a failure`);
    const watched = sources.some((s) => s.url.includes("/jobs/e1/events"));
    assert.strictEqual(watched, watches, `a ${status} conflict ${watches ? "watches" : "does not watch"} the job`);
    if (!watches) {
      assert.ok(server.count("GET", "/api/v1/sessions") > listsBefore, "an already-done job refreshes the library");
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
    erroredRow(doc, "e1").querySelector(".va-row__retry").click();
    await drain();
    assert.ok(erroredRow(doc, "e1"), "a refused retry keeps the row");
    assert.ok(!erroredRow(doc, "e1").querySelector(".va-row__retry").disabled, "the row's controls re-enable");
    assert.deepStrictEqual(notices(doc), [["error", "Couldn't try e1.wav again", reason, ["Dismiss"]]],
      "the refusal is an error notice with the reason");
    erroredRow(doc, "e1").querySelector(".va-row__retry").click();
    await drain();
    assert.strictEqual(server.count("POST", "/api/v1/jobs/e1/analyze"), 2, "the row can be retried again");
  }
}

// The library's Compare picks two rows, then Compare these deep-links to #studio/<a>/vs/<b>; the route opens
// the compare view from one fetch per take, and the view carries each take's
// stored contour. Deleting one of the two takes tears the view down.
async function compareFromLibraryThenDeleteHalf() {
  const server = new FakeServer(TWO);
  const { window, doc, canvasCalls } = await boot(server);
  const button = (label) => [...doc.querySelectorAll("#studio-library button")].find((b) => b.textContent === label);
  assert.ok(button("Compare"), "two takes offer a Compare button");
  const pickText = () => doc.querySelector(".va-library__pick-text").textContent;
  // Escape leaves picking, back on Compare.
  button("Compare").click();
  assert.strictEqual(pickText(), "Pick two recordings to compare.");
  libRow(doc, "s1").querySelector(".va-row__main").dispatchEvent(new window.KeyboardEvent("keydown", { key: "Escape", bubbles: true }));
  assert.strictEqual(doc.querySelector(".va-library__pick-text"), null, "Escape leaves picking");
  assert.strictEqual(doc.activeElement, button("Compare"), "focus returns to Compare");
  button("Compare").click();
  libRow(doc, "s1").querySelector(".va-row__main").click();
  assert.strictEqual(pickText(), "1 of 2 picked. Pick one more.");
  libRow(doc, "s2").querySelector(".va-row__main").click();
  await drain();
  assert.strictEqual(pickText(), "Compare 1 Jun and 2 Jun");
  assert.strictEqual(window.location.hash, "#studio", "picking rows opens nothing yet");
  button("Compare these").click();
  await drain();
  const pair = compareLogic.parseCompareArg(window.location.hash.replace(/^#studio\//, ""));
  assert.ok(pair, `the Compare button routes to a compare deep link (${window.location.hash})`);
  assert.deepStrictEqual([pair.aId, pair.bId].sort(), ["s1", "s2"]);
  assert.ok(doc.getElementById("studio-compare"), "the compare view mounts");
  assert.strictEqual(server.count("GET", "/api/v1/sessions/s1"), 1, "one fetch per take");
  assert.strictEqual(server.count("GET", "/api/v1/sessions/s2"), 1, "one fetch per take");
  assert.deepStrictEqual(openSessions(doc), [], "no single session is marked open during compare");

  // Both stored reports fall on 1 Jun, so the heading names the takes.
  assert.strictEqual(doc.querySelector("#studio-compare h1").textContent, "Compare s2.wav and s1.wav");
  assert.ok((canvasCalls.lineTo || 0) > 0, "the overlay draws with the view");
  const textsBefore = 0;
  // Pitch-axis ticks (resonance ticks sit above 1000 Hz here): the axis must
  // reach down to the stored reference ranges (lowest 90 Hz) and up to the
  // stored contour (peak 320 Hz, above every range).
  const ticks = canvasCalls.texts.slice(textsBefore).map(Number).filter((n) => Number.isFinite(n) && n < 1000);
  assert.ok(ticks.some((t) => t <= 100), `the pitch axis spans the stored reference ranges: ${ticks}`);
  assert.ok(ticks.some((t) => t >= 300), `the pitch axis spans the stored contour: ${ticks}`);

  deleteRow(doc, pair.aId);
  await drain();
  assert.strictEqual(doc.getElementById("studio-compare"), null, "deleting a compared take closes compare");
  assert.strictEqual(window.location.hash, "#studio", "the dangling compare link is dropped");
  assert.ok(!showsError(doc), "the surface does not report an error");
}

// Leaving the compare route tears the view down; a plain #studio/<id> after
// it opens a single session.
async function compareRouteAway() {
  const server = new FakeServer(TWO);
  const { window, doc } = await boot(server);
  await setHash(window, compareLogic.compareArg("s2", "s1"));
  assert.ok(doc.getElementById("studio-compare"), "the compare deep link opens compare");
  await setHash(window, "home");
  assert.strictEqual(doc.getElementById("studio-compare"), null, "leaving the route tears compare down");
  await setHash(window, "studio/s2");
  assert.strictEqual(doc.getElementById("studio-compare"), null);
  assert.deepStrictEqual(openSessions(doc), ["s2"], "a plain session link opens that session");

  // Close returns to the library, with focus on its Compare.
  await setHash(window, compareLogic.compareArg("s2", "s1"));
  [...doc.querySelectorAll("#studio-compare button")].find((b) => b.textContent === "Close").click();
  await drain();
  assert.strictEqual(window.location.hash, "#studio");
  assert.strictEqual(doc.getElementById("studio-compare"), null, "Close tears compare down");
  assert.ok(libraryPage(doc), "Close returns to the library");
  assert.strictEqual(doc.activeElement.textContent, "Compare", "focus returns to Compare");
}

// Route changes and session loads share one load generation: only a real
// supersession cancels an in-flight load.
async function loadGenerations() {
  // A bare route change with no compare open must not cancel a pending load.
  let server = new FakeServer(TWO);
  let booted = await boot(server);
  server.hold("s1");
  await setHash(booted.window, "studio/s1");
  await setHash(booted.window, "home");
  server.release("s1");
  await drain();
  assert.deepStrictEqual(openSessions(booted.doc), ["s1"], "a bare route change keeps the pending load");

  // A -> B -> A before B resolves: B's late response must not replace A.
  server = new FakeServer(TWO);
  booted = await boot(server);
  await setHash(booted.window, "studio/s1");
  server.hold("s2");
  await setHash(booted.window, "studio/s2");
  await setHash(booted.window, "studio/s1");
  server.release("s2");
  await drain();
  assert.deepStrictEqual(openSessions(booted.doc), ["s1"], "returning to the open session cancels the pending one");

  // Opening compare supersedes a pending single-session load.
  server = new FakeServer(TWO);
  booted = await boot(server);
  server.hold("s1");
  await setHash(booted.window, "studio/s1");
  await setHash(booted.window, compareLogic.compareArg("s2", "s1"));
  server.release("s1");
  await drain();
  assert.ok(booted.doc.getElementById("studio-compare"), "compare stays open");
  assert.deepStrictEqual(openSessions(booted.doc), [], "the superseded session does not load");
}


// ── app.ts shell wiring ─────────────────────────────────────────────────────

// #studio alone shows the library default state; a session loads only when
// the route names one. Customize shows on Home only. Closing a session drops
// the deep link without adding a history entry.
async function routesAndCustomize() {
  const server = new FakeServer(TWO);
  const { window, doc } = await boot(server);
  const customize = doc.getElementById("home-customize-btn");
  assert.strictEqual(server.count("GET", "/api/v1/sessions/s1") + server.count("GET", "/api/v1/sessions/s2"), 0,
    "#studio alone loads no session");
  assert.ok(libraryPage(doc), "#studio shows the library page");
  assert.ok(hidden(customize), "Customize is hidden on Studio");

  await setHash(window, "studio/s1");
  assert.strictEqual(server.count("GET", "/api/v1/sessions/s1"), 1);
  assert.ok(!hidden(doc.getElementById("main-content")), "the session renders");
  const entries = window.history.length;
  doc.querySelector(".va-header__back").click();
  await drain();
  assert.strictEqual(window.location.hash, "#studio");
  assert.strictEqual(window.history.length, entries, "closing adds no history entry");
  assert.ok(hidden(doc.getElementById("main-content")), "closing hides the session");
  assert.ok(libraryPage(doc), "closing shows the library page");

  await setHash(window, "home");
  assert.ok(hidden(customize), "Done is hidden on Home");
  await setHash(window, "practice");
  assert.ok(hidden(customize), "Customize is hidden on Practice");
}

// A session added on another surface in this tab (a backup import in
// Settings) shows in the library on returning to Studio. Moving between sessions
// inside Studio does not reload the list.
async function libraryReloadsOnReturn() {
  const server = new FakeServer({ items: [summary("s2", "2026-06-01T10:00:00Z")] });
  const { window, doc } = await boot(server);
  assert.ok(libRow(doc, "s2"));
  assert.ok(!libRow(doc, "s1"));

  await setHash(window, "settings");
  server.library = TWO;
  await setHash(window, "studio");
  assert.ok(libRow(doc, "s1"), "the imported session shows on returning to Studio");

  const lists = server.count("GET", "/api/v1/sessions");
  libRow(doc, "s1").querySelector(".va-row__main").click();
  await drain();
  assert.strictEqual(window.location.hash, "#studio/s1");
  assert.strictEqual(server.count("GET", "/api/v1/sessions"), lists, "opening a session keeps the loaded list");
}

// A reload that finds the same sessions keeps the rows, so the row the reader focused
// keeps focus.
async function libraryKeepsFocusOnSameList() {
  const server = new FakeServer(TWO);
  const { window, doc } = await boot(server);
  libRow(doc, "s1").querySelector(".va-row__main").focus();

  const lists = server.count("GET", "/api/v1/sessions");
  await setHash(window, "settings");
  await setHash(window, "studio");
  assert.ok(server.count("GET", "/api/v1/sessions") > lists, "returning to Studio reloads the library");
  assert.strictEqual(doc.activeElement?.closest(".va-row")?.getAttribute("data-session-id"), "s1",
    "the focused row keeps focus");
}

// Back from #studio/<id> to #studio closes the report, as the Close button does. An upload
// while a report is open closes it and follows the new job.
async function backClosesReport() {
  const server = new FakeServer(TWO);
  server.handlers.push(async (method, path) => {
    if (method === "POST" && path === "/api/v1/jobs") return jsonResponse({ job_id: "up1" });
    return undefined;
  });
  const { window, doc, sources } = await boot(server);
  libRow(doc, "s1").querySelector(".va-row__main").click();
  await drain();
  assert.ok(!hidden(doc.getElementById("main-content")), "the row opens its report");

  window.history.back();
  await drain();
  assert.strictEqual(window.location.hash, "#studio");
  assert.ok(hidden(doc.getElementById("main-content")), "Back hides the report");
  assert.ok(libraryPage(doc), "Back shows the library page");
  assert.deepStrictEqual(openSessions(doc), [], "Back closes the reading");

  await setHash(window, "studio/s2");
  assert.deepStrictEqual(openSessions(doc), ["s2"], "a session opens again after Back");
  chooseFile(window, doc.getElementById("file-input"), "take.wav");
  await drain();
  assert.strictEqual(window.location.hash, "#studio", "the upload drops the open session's link");
  assert.deepStrictEqual(openSessions(doc), [], "the upload closes the open session");
  assert.deepStrictEqual(sources.map((s) => s.url), ["/api/v1/jobs/up1/events"], "the upload's job is followed");
  assert.deepStrictEqual(notices(doc), [["progress", "Analyzing take.wav", "Waiting for the analyzer to start…", []]],
    "the upload is followed in a progress notice");
}

// A report leads with the reading: the recording's name and date, the headline about each banded
// metric and the hero scales. "Everything measured" follows them with every family closed; a
// family's button opens that family's metric bay. The library row of the open recording is
// marked current, for the desktop rail.
async function reportHierarchy() {
  const server = new FakeServer(TWO);
  server.handlers.push(async (method, path) => (method === "GET" && path === "/api/v1/sessions/s1"
    ? jsonResponse({
      ...sessionPayload("s1"), label: "Harbour reading", timestamp: "2026-10-15T09:30:00Z", duration_seconds: 24,
      result: { ...FULL_RESULT, targets: { pitch: { low: 165, high: 255 }, resonance: { low: 1175, high: 1300 },
        expressiveness: { low: 3.0, high: 6.0 } }, near_margins: { pitch: 1, resonance: 1, expressiveness: 0.5 } },
    })
    : undefined));
  const { window, doc } = await boot(server, {}, "studio/s1");
  const top = doc.getElementById("studio-top");
  assert.strictEqual(top.querySelector("h1").textContent, "Harbour reading · 15 Oct, 0:24");
  // 182.4 Hz is inside 165–255 Hz; 1078 Hz is 97 Hz under 1175 Hz, past the 1-semitone margin.
  assert.strictEqual(top.querySelector(".va-reading__headline").textContent,
    "Your pitch sat inside your band; your resonance sat 97 Hz under your band.");
  assert.deepStrictEqual(Array.from(top.querySelectorAll('.va-band-scale[data-size="hero"] .bs-label'), (n) => n.textContent),
    ["Pitch", "Resonance", "Expressiveness"]);

  const card = doc.querySelector('[data-block="everything_measured"]');
  assert.ok(top.compareDocumentPosition(card) & window.Node.DOCUMENT_POSITION_FOLLOWING, "the card follows the reading");
  const open = () => Array.from(doc.querySelectorAll(".va-family[data-open]"), (n) => n.dataset.family);
  assert.deepStrictEqual(open(), [], "every family starts closed");
  const resonance = Array.from(card.querySelectorAll("button")).find((b) => b.textContent.startsWith("Resonance "));
  resonance.click();
  assert.deepStrictEqual(open(), ["Resonance"]);
  const bay = doc.querySelector('.va-family[data-family="Resonance"] [data-block="patch_bay"]');
  assert.strictEqual(resonance.textContent, "Resonance " + bay.querySelectorAll(".cell").length,
    "the button counts the family's cells");

  const current = Array.from(doc.querySelectorAll('.va-row__main[aria-current="page"]'),
    (n) => n.closest("[data-session-id]").getAttribute("data-session-id"));
  assert.deepStrictEqual(current, ["s1"], "the open recording's row is current");
}

// A page opened at #studio/<id> loads that session once.
async function deepLinkBoot() {
  const server = new FakeServer(TWO);
  const { doc } = await boot(server, {}, "studio/s1");
  assert.strictEqual(server.count("GET", "/api/v1/sessions/s1"), 1);
  assert.strictEqual(doc.getElementById("transport-title").textContent, "s1.wav");
  assert.deepStrictEqual(openSessions(doc), ["s1"]);
}

// A load that resolves after the user closed the session does not paint.
async function closeCancelsPendingLoad() {
  const server = new FakeServer(TWO);
  const { window, doc } = await boot(server);
  server.hold("s1");
  await setHash(window, "studio/s1");
  await setHash(window, "studio");
  server.release("s1");
  await drain();
  assert.strictEqual(window.location.hash, "#studio");
  assert.ok(hidden(doc.getElementById("main-content")), "the late session stays hidden");
  assert.notStrictEqual(doc.getElementById("transport-title").textContent, "s1.wav");
  assert.deepStrictEqual(openSessions(doc), []);
}

// Phrase cards render with a banded result and clear on close.
async function phraseCards() {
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
  await setHash(window, "studio/s1");
  const card = doc.getElementById("phrase-consistency-card");
  assert.ok(card, "the phrase cards render for a result with a target band");
  assert.strictEqual(card.querySelectorAll(".va-phrase").length, 2);
  doc.querySelector(".va-header__back").click();
  await drain();
  assert.strictEqual(doc.getElementById("phrase-consistency-card"), null, "closing clears the phrase cards");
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
  const absent = await boot(sketchServer(false), {}, "studio/s1");
  const bare = absent.doc.getElementById("studio-sketch");
  assert.ok(absent.doc.getElementById("studio-bays").textContent, "the report rendered");
  assert.strictEqual(bare.childElementCount, 0, "no panel without the synthesizer");
  assert.ok(bare.classList.contains("hidden"));

  const server = sketchServer(true);
  const { window, doc } = await boot(server, {}, "studio/s1");
  const urls = sketchObjectUrls(window);
  const panel = doc.getElementById("studio-sketch");
  assert.ok(!panel.classList.contains("hidden"), "the panel shows with the synthesizer");
  assert.strictEqual(panel.querySelector("h2").textContent, "Hear it");
  assert.ok(panel.textContent.includes("A synthetic sketch of your measurements, not your voice."));
  assert.ok(doc.getElementById("studio-top").compareDocumentPosition(panel) & window.Node.DOCUMENT_POSITION_FOLLOWING,
    "the panel follows the reading");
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

  doc.querySelector(".va-header__back").click();
  await drain();
  assert.deepStrictEqual(urls.revoked.sort(), ["blob:sketch-0", "blob:sketch-1"], "closing frees both sketches");
  assert.strictEqual(panel.childElementCount, 0);
}

// A side the server cannot sketch drops out; the other side still plays.
async function hearItSideUnavailable() {
  const server = sketchServer(true, (kind) => (kind === "take"
    ? operationError(422, "sketch_unavailable", "Whole-recording F1-F3 are required")
    : undefined));
  const { window, doc } = await boot(server, {}, "studio/s1");
  sketchObjectUrls(window);
  const panel = doc.getElementById("studio-sketch");
  const [take, target] = panel.querySelectorAll('[role="group"] button');
  take.click();
  await drain();
  assert.strictEqual(take.hidden, true, "the refused side is hidden");
  assert.strictEqual(target.hidden, false);
  assert.ok(!showsError(doc), "a refused side is not an error");
  target.click();
  await drain();
  assert.strictEqual(panel.querySelector("audio").getAttribute("src"), "blob:sketch-0");
}

const CASES = {
  "library-reloads-on-return": libraryReloadsOnReturn,
  "select-and-close": selectAndClose,
  "retry-then-fail-again": retryThenFailAgain,
  "retry-then-done": retryThenDone,
  "retry-benign-conflicts": retryBenignConflicts,
  "retry-failures": retryFailures,
  "compare-from-library-then-delete-half": compareFromLibraryThenDeleteHalf,
  "compare-route-away": compareRouteAway,
  "load-generations": loadGenerations,
  "routes-and-customize": routesAndCustomize,
  "library-keeps-focus-on-same-list": libraryKeepsFocusOnSameList,
  "back-closes-report": backClosesReport,
  "deep-link-boot": deepLinkBoot,
  "report-hierarchy": reportHierarchy,
  "close-cancels-pending-load": closeCancelsPendingLoad,
  "phrase-cards": phraseCards,
  "live-socket-origin": liveSocketOrigin,
  "hear-it": hearIt,
  "hear-it-side-unavailable": hearItSideUnavailable,
};

runCase(CASES, process.argv[2]);
