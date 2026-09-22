import { appHtml, appScript } from "./module-entry.mjs";
// jsdom harness for the Practice saved-analysis watcher behavioral test.
//
// Usage: node practice_watcher.mjs
// Boots the Practice surface in jsdom (from the real index.html + static
// scripts), then drives watchSavedAnalysis() through each exhaustion->probe
// outcome and the superseded-watcher guard, writing a JSON object to stdout
// mapping each case name to the resulting saved-note text. The pytest wrapper
// (tests/test_web/test_practice_watcher_js.py) asserts the per-case text, so a
// logic inversion (e.g. swapping showReady/showFailed) fails the suite.
//
// Sibling to home_render.mjs (the Home/Practice DOM snapshot harness). Where
// that one serializes static DOM, this one is *event-driven*: a capturing
// FakeEventSource lets the test force SSE reconnect exhaustion, and a
// programmable /jobs/{id} probe route lets it drive the probe to done / error
// / still-running / 404 / network-error / hung outcomes. Each case builds its
// own fresh JSDOM so the module-level watcher state cannot leak between cases
// (except the superseded case, which deliberately drives two takes in one).

import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

import { JSDOM, ResourceLoader, VirtualConsole } from "jsdom";

process.on("unhandledRejection", (reason) => {
  const message = reason instanceof Error ? reason.stack || reason.message : String(reason);
  process.stderr.write(`unhandled rejection: ${message}\n`);
  process.exit(1);
});

const HERE = dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = resolve(HERE, "..", "..");
const STATIC_DIR = resolve(REPO_ROOT, "src/vocal_analyzer/web/static");
const INDEX_HTML_PATH = resolve(STATIC_DIR, "index.html");
const OPEN_WINDOWS = new Set();

function closeAllWindows() {
  for (const window of OPEN_WINDOWS) window.close();
  OPEN_WINDOWS.clear();
}

function writeStdout(payload) {
  return new Promise((resolveWrite, rejectWrite) => {
    process.stdout.write(payload, (error) => {
      if (error) rejectWrite(error);
      else resolveWrite();
    });
  });
}

// The vendored Chart.js bundle would overwrite the beforeParse Chart stub —
// stub it out (same contract as home_render.mjs / render.mjs).
const STUBBED_LOCAL_SCRIPTS = ["vendor/chart.umd.js"];

class HarnessResourceLoader extends ResourceLoader {
  fetch(url, options) {
    const entry = appScript(url);
    if (entry) return Promise.resolve(entry);
    if (url.startsWith("http://") || url.startsWith("https://")) {
      return Promise.reject(new Error(`harness blocked unknown external URL: ${url}`));
    }
    if (STUBBED_LOCAL_SCRIPTS.some((needle) => url.endsWith(needle))) {
      return Promise.resolve(Buffer.from(""));
    }
    if (url.endsWith(".css")) {
      // Stylesheets are irrelevant here and the Tailwind bundle uses CSS
      // jsdom's parser rejects.
      return Promise.resolve(Buffer.from(""));
    }
    return super.fetch(url, options);
  }
}

// Benign boot bodies so the shell initializes without throwing — the same
// canned shapes home_render.mjs uses.
function defaultFetchBodies() {
  return {
    config: { models: [], default_model: "", show_classification: true },
    docsLinks: {},
    sessions: {
      items: [],
      next_cursor: null,
      targets: {
        pitch: { low: 165, high: 255 },
        resonance: { low: 1175, high: 1300 },
      },
    },
    references: { references: [] },
    practiceRecords: { items: [] },
    preferences: {
      schema_version: 1,
      target_overrides: {},
      layout: {},
      display: { resonance_unit: "dispersion_hz", default_timeline_zoom: "phrase" },
    },
    exercises: { exercises: [] },
    uiCatalog: { surfaces: [] },
  };
}

// Route the boot GETs to canned bodies and every GET /jobs/{id} probe to a
// per-job responder the test installs. A responder returns a Response, or a
// Promise (so the superseded/hung cases can defer or hang the probe).
function makeFetchStub(bodies, probeResponders) {
  const routes = [
    [/\/api\/v1\/config/, "config"],
    [/\/api\/v1\/docs-links/, "docsLinks"],
    [/\/api\/v1\/practice-records/, "practiceRecords"],
    [/\/api\/v1\/targets/, "sessions"],
    [/\/api\/v1\/sessions/, "sessions"],
    [/\/api\/v1\/references/, "references"],
    [/\/api\/v1\/preferences/, "preferences"],
    [/\/api\/v1\/exercises/, "exercises"],
    [/\/api\/v1\/ui\/catalog/, "uiCatalog"],
  ];
  // GET /api/v1/jobs/{id} — the probe. Not /events (EventSource), /audio, or
  // /analyze (POST). The id is captured so the responder map is keyed by it.
  const probePattern = /\/api\/v1\/jobs\/([^/?]+)$/;

  return async (input, init) => {
    const url = typeof input === "string" ? input : input.url;
    const probeMatch = url.match(probePattern);
    if (probeMatch) {
      const jobId = probeMatch[1];
      const responder = probeResponders[jobId];
      if (!responder) {
        throw new Error(`no probe responder installed for job ${jobId} (${url})`);
      }
      return responder(init || {});
    }
    for (const [pattern, key] of routes) {
      if (pattern.test(url)) {
        return new Response(JSON.stringify(bodies[key]), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
    }
    throw new Error(`harness fetch stub has no route for ${url}`);
  };
}

// Build a fresh JSDOM with the Practice surface activated. `sources` collects
// every FakeEventSource so a case can drive frames into the watcher's stream;
// `probeResponders` is the job-id -> responder map the fetch stub consults.
async function buildPractice(sources, probeResponders) {
  const bodies = defaultFetchBodies();
  const html = appHtml();
  const virtualConsole = new VirtualConsole();
  // Fail on script-load / console.error, but NOT on console.warn: the probe's
  // network-error and abort paths warn by design, and this harness exists to
  // drive exactly those paths.
  virtualConsole.on("jsdomError", (err) => {
    process.stderr.write(`[jsdom] ${err.message}\n`);
  });
  virtualConsole.on("error", (...args) => {
    process.stderr.write(`[console.error] ${args.map(String).join(" ")}\n`);
  });

  const dom = new JSDOM(html, {
    url: pathToFileURL(INDEX_HTML_PATH).href,
    runScripts: "dangerously",
    resources: new HarnessResourceLoader(),
    pretendToBeVisual: true,
    virtualConsole,
    beforeParse(window) {
      window.Chart = class ChartStub {
        constructor() {}
        update() {}
        destroy() {}
        resize() {}
      };
      window.Chart.register = () => {};
      window.Chart.defaults = { font: {}, color: "" };
      window.HTMLCanvasElement.prototype.getContext = function () {
        return new Proxy({}, { get() { return () => undefined; } });
      };
      window.requestAnimationFrame = (cb) => {
        window.queueMicrotask(() => cb(window.performance.now()));
        return 0;
      };
      window.cancelAnimationFrame = () => {};
      window.fetch = makeFetchStub(bodies, probeResponders);

      // Capturing EventSource: record every instance and expose emit() so the
      // test can push SSE frames (job-events.js reads {data} off the event).
      window.EventSource = class {
        constructor(url) {
          this.url = url;
          this.closed = false;
          this.listeners = {};
          sources.push(this);
        }
        addEventListener(name, fn) {
          this.listeners[name] = fn;
        }
        emit(name, data) {
          // A closed source is silent — like a real EventSource — so a test
          // can prove close() actually severs a superseded take's stream.
          if (this.closed) return;
          if (this.listeners[name]) this.listeners[name]({ data });
        }
        close() {
          this.closed = true;
        }
      };
    },
  });
  OPEN_WINDOWS.add(dom.window);

  await new Promise((resolveLoad) => {
    if (dom.window.document.readyState === "complete") {
      resolveLoad();
    } else {
      dom.window.addEventListener("load", () => resolveLoad(), { once: true });
    }
  });
  await drainMicrotasks(8);

  const { window } = dom;
  window.location.hash = "practice";
  window.VocalAnalyzerPractice.activate();
  await drainMicrotasks(8);

  const hooks = window._practiceTestHooks;
  if (!hooks || typeof hooks.watchSavedAnalysis !== "function" || !hooks.ui) {
    throw new Error(
      "window._practiceTestHooks.watchSavedAnalysis / ui not exposed — the " +
        "test hook at the end of practice.js' IIFE must expose them.",
    );
  }
  return { window, hooks };
}

async function drainMicrotasks(rounds) {
  for (let i = 0; i < rounds; i += 1) {
    await new Promise((r) => setImmediate(r));
  }
}

// job-events.js caps native reconnects at 10; the 11th payload-less error
// crosses the cap and fires onError({exhausted:true}).
function exhaust(source) {
  for (let i = 0; i < 11; i += 1) source.emit("error", undefined);
}

function findSource(sources, jobId) {
  const src = sources.find((s) => s.url && s.url.includes("/jobs/" + jobId + "/events"));
  if (!src) throw new Error(`no EventSource opened for job ${jobId}`);
  return src;
}

function jsonResponse(body, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

// Drive one exhaustion->probe outcome: install the probe responder, start the
// watcher, exhaust its SSE stream, let the probe settle, and return the note.
async function driveOutcome(jobId, responder) {
  const sources = [];
  const probeResponders = { [jobId]: responder };
  const { hooks } = await buildPractice(sources, probeResponders);
  const note = hooks.ui.savedNoteText;
  note.textContent = "PENDING";
  hooks.watchSavedAnalysis(jobId);
  exhaust(findSource(sources, jobId));
  await drainMicrotasks(8);
  return note.textContent;
}

// Drive a *direct* SSE terminal frame (the common case — the stream reports the
// terminal state itself, no reconnect exhaustion / probe). No probe responder
// is installed, so an accidental probe throws and fails the run.
async function driveDirectFrame(jobId, frameName, frameData) {
  const sources = [];
  const { hooks } = await buildPractice(sources, {});
  const note = hooks.ui.savedNoteText;
  note.textContent = "PENDING";
  hooks.watchSavedAnalysis(jobId);
  findSource(sources, jobId).emit(frameName, frameData);
  await drainMicrotasks(4);
  return note.textContent;
}

// The superseded-watcher guard: take A's watcher exhausts and its probe is in
// flight when take B's Save starts a new watcher. When A's probe finally
// resolves "done", the per-take generation token must stop it from clobbering
// take B's note.
async function driveSuperseded() {
  const sources = [];
  let resolveProbeA;
  const probeResponders = {
    A: () => new Promise((res) => { resolveProbeA = res; }),
    B: () => jsonResponse({ status: "analyzing" }),
  };
  const { hooks } = await buildPractice(sources, probeResponders);
  const note = hooks.ui.savedNoteText;

  // Take A: start the watcher, exhaust it so its probe fires (and hangs,
  // unresolved). The note now reads A's "checking…".
  hooks.watchSavedAnalysis("A");
  exhaust(findSource(sources, "A"));
  await drainMicrotasks(4);

  // Take B: a new Save supersedes A. Simulate B's own save note.
  hooks.watchSavedAnalysis("B");
  note.textContent = "TAKE_B_RUNNING";
  await drainMicrotasks(2);

  // A's probe finally resolves "done" — its showReady must NO-OP under the
  // generation guard, leaving take B's note intact.
  resolveProbeA(jsonResponse({ status: "done" }));
  await drainMicrotasks(8);
  return note.textContent;
}

// The shared watcher module is absent entirely: the note must degrade from the
// caller's non-terminal "running" to the refresh hint, not stay pinned.
async function driveNoJobEvents() {
  const sources = [];
  const { window, hooks } = await buildPractice(sources, {});
  const note = hooks.ui.savedNoteText;
  note.textContent = "RUNNING"; // stands in for the caller's "…is running." note
  window.vaJobEvents = null;
  hooks.watchSavedAnalysis("noje");
  await drainMicrotasks(2);
  return note.textContent;
}

// watchJob returns null (no EventSource support): the attach-fallback must also
// degrade the note to the refresh hint rather than leave it non-terminal.
async function driveWatchJobNull() {
  const sources = [];
  const { window, hooks } = await buildPractice(sources, {});
  const note = hooks.ui.savedNoteText;
  note.textContent = "RUNNING";
  window.EventSource = undefined; // watchJob short-circuits to null
  hooks.watchSavedAnalysis("nowatch");
  await drainMicrotasks(2);
  return note.textContent;
}

// A ready outcome whose post-ready list refresh throws: the terminal READY
// note must survive. Without the swallow-and-log guard the refresh exception
// would bubble into the probe's catch and revert the note to the refresh hint.
async function driveReadyThrowingRefresh() {
  const sources = [];
  const { window, hooks } = await buildPractice(sources, {
    thrower: () => jsonResponse({ status: "done" }),
  });
  const note = hooks.ui.savedNoteText;
  note.textContent = "PENDING";
  window.VocalAnalyzerHome = {
    reload() {
      throw new Error("home repaint boom");
    },
  };
  hooks.watchSavedAnalysis("thrower");
  exhaust(findSource(sources, "thrower"));
  await drainMicrotasks(8);
  return note.textContent;
}

// The superseded guard against a *live* (not-yet-exhausted) take A: B's Save
// must close A's still-open stream, and A's late "done" frame must neither be
// delivered (stream closed) nor clobber B's note (generation guard). Returns
// both the note and whether A's source was actually closed.
async function driveSupersededLive() {
  const sources = [];
  const { hooks } = await buildPractice(sources, {});
  const note = hooks.ui.savedNoteText;

  hooks.watchSavedAnalysis("liveA");
  const sourceA = findSource(sources, "liveA");
  await drainMicrotasks(2);

  // Take B supersedes A while A is still streaming.
  hooks.watchSavedAnalysis("liveB");
  note.textContent = "TAKE_B_RUNNING";
  await drainMicrotasks(2);

  // A late "done" on A's stream must be a no-op: the stream is closed, and even
  // if it were delivered the generation guard drops the note write.
  sourceA.emit("done", JSON.stringify({ job_id: "liveA" }));
  await drainMicrotasks(4);
  return { note: note.textContent, sourceAClosed: sourceA.closed };
}

// A hung probe: the responder never resolves except on abort. Intercept the
// probe's abort timer (setTimeout) and fire it by hand, so the 10s
// AbortController fires deterministically — no dependence on a real timer
// racing the microtask drain. The probe then rejects (AbortError) and degrades
// to the refresh hint instead of leaving "checking…" forever.
async function driveHung() {
  const sources = [];
  const probeResponders = {
    hung: (init) =>
      new Promise((_res, reject) => {
        init.signal.addEventListener("abort", () => {
          const err = new Error("aborted");
          err.name = "AbortError";
          reject(err);
        });
      }),
  };
  const { window, hooks } = await buildPractice(sources, probeResponders);
  const note = hooks.ui.savedNoteText;
  note.textContent = "PENDING";
  // Capture the probe's timeout callback instead of scheduling it, so the test
  // controls exactly when the 10s abort fires.
  const realSetTimeout = window.setTimeout.bind(window);
  let abortTimer = null;
  window.setTimeout = (fn, ms) => {
    if (ms === 10000) {
      abortTimer = fn;
      return -1;
    }
    return realSetTimeout(fn, ms);
  };
  try {
    hooks.watchSavedAnalysis("hung");
    exhaust(findSource(sources, "hung"));
    await drainMicrotasks(2); // let the probe fetch start and hang
    if (typeof abortTimer !== "function") {
      throw new Error("the saved-analysis probe did not arm a 10s abort timer");
    }
    abortTimer(); // fire the timeout -> controller.abort()
    await drainMicrotasks(8);
  } finally {
    window.setTimeout = realSetTimeout;
  }
  return note.textContent;
}

async function main() {
  let payload;
  try {
    const results = {};
    // Direct SSE terminal frames — the common case (no exhaustion / probe).
    results.sse_done = await driveDirectFrame("sdone", "done", JSON.stringify({ job_id: "sdone" }));
    results.sse_error = await driveDirectFrame(
      "serr",
      "error",
      JSON.stringify({ code: "boom", message: "Transcription failed" }),
    );
    // Exhaustion -> probe outcomes.
    results.ready = await driveOutcome("ready", () => jsonResponse({ status: "done" }));
    results.failed = await driveOutcome("failed", () => jsonResponse({ status: "error" }));
    results.needs_refresh = await driveOutcome("running", () =>
      jsonResponse({ status: "analyzing" }),
    );
    results.http_500 = await driveOutcome("srverr", () =>
      jsonResponse({ detail: "boom" }, 500),
    );
    results.probe_error = await driveOutcome("neterr", () =>
      Promise.reject(new Error("network down")),
    );
    results.gone_404 = await driveOutcome("gone", () =>
      jsonResponse({ detail: "not found" }, 404),
    );
    results.hung_timeout = await driveHung();
    results.no_job_events = await driveNoJobEvents();
    results.watchjob_null = await driveWatchJobNull();
    results.ready_throwing_refresh = await driveReadyThrowingRefresh();
    results.superseded = await driveSuperseded();
    results.superseded_live = await driveSupersededLive();
    payload = JSON.stringify(results);
  } finally {
    closeAllWindows();
  }
  await writeStdout(payload);
}

main().catch((err) => {
  closeAllWindows();
  process.stderr.write(`harness failed: ${err.stack || err.message}\n`);
  process.exit(1);
});
