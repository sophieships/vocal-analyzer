import { appHtml, appScript } from "./module-entry.mjs";
// jsdom harness for the Home / Practice DOM render tests.
//
// Usage: node home_render.mjs <scenario1.json> [scenario2.json ...]
// Renders each scenario in its own fresh JSDOM (sequentially, so the
// per-scenario isolation the tests rely on is preserved) and writes a
// single JSON object to stdout mapping each scenario's basename to the
// normalized serialized DOM of its target view (#home-view or
// #practice-view). One process still amortizes jsdom startup, while every
// scenario window is closed after serialization so app timers cannot keep
// the process alive.
//
// Sibling to render.mjs (the analyzer dashboard golden). Where that
// harness drives one fixed renderer (renderResultPayload), this
// one boots the same shell but is *scenario-driven*: a JSON file seeds
// the boot-time fetch responses (so home.ts' loadSessions/loadPractice
// paint real rows) and selects which surface to serialize. The Practice
// post-stop summary scenario additionally seeds the practice take's
// samples and drives the real finishSession via its test hook, exercising
// the post-Stop recap DOM without any live-mic streaming.
//
// A scenario file looks like:
//   {
//     "view": "home" | "practice",
//     "fetch": { "sessions": {...}, "practiceRecords": {...}, ... },
//     "practice": { ...seed for the post-stop summary... },  // view=practice
//     "clicks": ["css selector", ...]  // optional: clicked in order after the
//                                      // surface paints, so a scenario can
//                                      // drive interactive render branches
//                                      // (e.g. expanding a practice cluster)
//     "routes": [{ "method": "DELETE", "url": "/api/v1/sessions/s1",
//                  "status": 204, "body": {...} }],  // optional, see routeResponse
//     "confirm": true,                // optional: window.confirm's answer
//     "expectConsole": ["substring"], // optional: warnings the scenario must emit
//     "steps": [...]                  // optional: run after clicks, see runStep
//   }

import { readFileSync } from "node:fs";
import { basename, dirname, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

import { JSDOM, ResourceLoader, VirtualConsole } from "jsdom";

import { bootBodyKey, defaultBootBodies, installFetchClasses, jsonResponse } from "./boot-fetch.mjs";
import { serialize } from "./serialize.mjs";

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

function closeWindow(window) {
  if (!OPEN_WINDOWS.delete(window)) return;
  window.close();
}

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

// External URLs the harness stubs with an empty body (matched by
// String.prototype.includes). Anything else rejects so a new CDN
// dependency cannot be silently swallowed — same contract as render.mjs.
// The app currently has zero CDN dependencies (Chart.js is vendored).
const STUBBED_EXTERNAL_URLS = [];

// Local scripts stubbed with an empty body — same contract as render.mjs:
// the vendored Chart.js bundle would overwrite the beforeParse Chart stub.
const STUBBED_LOCAL_SCRIPTS = ["vendor/chart.umd.js"];

class HarnessResourceLoader extends ResourceLoader {
  fetch(url, options) {
    const entry = appScript(url);
    if (entry) return Promise.resolve(entry);
    if (url.startsWith("http://") || url.startsWith("https://")) {
      const stubbed = STUBBED_EXTERNAL_URLS.some((needle) => url.includes(needle));
      if (!stubbed) {
        return Promise.reject(
          new Error(
            `harness blocked unknown external URL: ${url}. ` +
              "If this is an intentional new dependency, add it to " +
              "STUBBED_EXTERNAL_URLS in home_render.mjs and decide how it " +
              "should be stubbed.",
          ),
        );
      }
      return Promise.resolve(Buffer.from(""));
    }
    if (STUBBED_LOCAL_SCRIPTS.some((needle) => url.endsWith(needle))) {
      return Promise.resolve(Buffer.from(""));
    }
    if (url.endsWith(".css")) {
      // Stylesheets don't affect the DOM-structure assertions and the
      // production Tailwind bundle uses CSS jsdom's parser rejects.
      return Promise.resolve(Buffer.from(""));
    }
    return super.fetch(url, options);
  }
}

// A scenario route answers any request whose method matches and whose URL
// matches the `url` regular expression, ahead of the boot routes. Routes added later (by a step)
// take precedence, so a step can change what a boot GET returns. A route
// without a body answers an empty body with its status. A route with
// `"hold": "name"` answers only when a `{ "release": "name" }` step runs.
function routeResponse(controls, method, url) {
  const routes = controls.routes;
  for (let i = routes.length - 1; i >= 0; i -= 1) {
    const route = routes[i];
    if ((route.method || "GET") !== method || !new RegExp(route.url).test(url)) continue;
    const status = route.status || 200;
    const respond = () => ("body" in route
      ? jsonResponse(route.body, status)
      : new Response(null, { status }));
    if (!route.hold) return respond();
    return new Promise((resolveHeld) => {
      (controls.held[route.hold] ||= []).push(() => resolveHeld(respond()));
    });
  }
  return null;
}

function makeFetchStub(bodies, controls) {
  // Routes come from boot-fetch.mjs; the body is taken from `bodies[key]`
  // so a scenario's overrides flow through.
  return async (input, init) => {
    const url = typeof input === "string" ? input : input.url;
    const method = (init && init.method) || "GET";
    // A scenario route may answer a mutating call the scenario drives on
    // purpose (a confirmed delete, a preference toggle).
    const routed = routeResponse(controls, method, url);
    if (routed) return routed;
    // Any other mutating call is save/discard/delete/upload wiring the
    // scenario did not drive, so it fired during render — a regression.
    // Fail loudly rather than answering a benign 200 that would let it pass
    // silently (mirrors the unrouted-GET throw below).
    if (method !== "GET") {
      throw new Error(
        `harness fetch stub received an unexpected ${method} ${url}. ` +
          "No scenario route answers it, so save/discard/delete/upload " +
          "wiring fired during render.",
      );
    }
    const key = bootBodyKey(url);
    if (key === "preferences" && controls.delayPreferencesPastSafety) {
      return new Promise((resolvePreferences) => {
        controls.resolvePreferences = () => resolvePreferences(jsonResponse(bodies[key]));
      });
    }
    if (key) return jsonResponse(bodies[key]);
    throw new Error(
      `harness fetch stub has no route for ${url}. ` +
        "If this is an intentional new boot-time call, add a route in " +
        "boot-fetch.mjs (BOOT_ROUTES and defaultBootBodies()).",
    );
  };
}

async function buildJsdom(bodies, options = {}) {
  const controls = {
    delayPreferencesPastSafety: Boolean(options.delayPreferencesPastSafety),
    resolvePreferences: null,
    routes: options.routes || [],
    held: {},
    eventSources: [],
    expectConsole: options.expectConsole || [],
    seenConsole: new Set(),
  };
  // Warnings the scenario declares as expected are recorded, not failures.
  const expected = (args) => {
    const text = args.map(String).join(" ");
    const match = controls.expectConsole.find((needle) => text.includes(needle));
    if (match) controls.seenConsole.add(match);
    return Boolean(match);
  };
  const html = appHtml();
  const virtualConsole = new VirtualConsole();
  // Any error-class signal from the page fails the run (the pytest wrapper
  // treats stderr output as a failure), so a console.warn from a broken
  // boot fetch or a script-load error cannot pass silently.
  virtualConsole.on("jsdomError", (err) => {
    process.stderr.write(`[jsdom] ${err.message}\n`);
  });
  virtualConsole.on("error", (...args) => {
    if (expected(args)) return;
    process.stderr.write(`[console.error] ${args.map(String).join(" ")}\n`);
  });
  virtualConsole.on("warn", (...args) => {
    if (expected(args)) return;
    process.stderr.write(`[console.warn] ${args.map(String).join(" ")}\n`);
  });

  const dom = new JSDOM(html, {
    url: pathToFileURL(INDEX_HTML_PATH).href,
    runScripts: "dangerously",
    resources: new HarnessResourceLoader(),
    pretendToBeVisual: true,
    virtualConsole,
    beforeParse(window) {
      // Freeze time so dateLabel()/"This month" formatting is deterministic.
      const FROZEN_NOW = Date.UTC(2026, 0, 15, 12, 0, 0);
      const RealDate = window.Date;
      class FrozenDate extends RealDate {
        constructor(...args) {
          if (args.length === 0) {
            super(FROZEN_NOW);
          } else {
            super(...args);
          }
        }
        static now() {
          return FROZEN_NOW;
        }
      }
      window.Date = FrozenDate;

      window.Chart = class ChartStub {
        constructor() {}
        update() {}
        destroy() {}
        resize() {}
      };
      window.Chart.register = () => {};
      window.Chart.defaults = { font: {}, color: "" };

      window.HTMLCanvasElement.prototype.getContext = function () {
        return new Proxy(
          {},
          {
            get() {
              return () => undefined;
            },
          },
        );
      };

      window.requestAnimationFrame = (cb) => {
        window.queueMicrotask(() => cb(window.performance.now()));
        return 0;
      };
      window.cancelAnimationFrame = () => {};

      installFetchClasses(window);
      window.fetch = makeFetchStub(bodies, controls);
      // jsdom has no structuredClone; the preferences store clones the
      // document for optimistic writes (the gender-coding toggle).
      window.structuredClone = structuredClone;
      if ("confirm" in options) window.confirm = () => options.confirm;

      // The delayed-preferences scenario advances both Home's 4s data timer
      // and 10s preference diagnostic immediately. Its preferences response
      // stays pending so the harness can prove the hard first-paint gate turns
      // into an error state, never default content.
      if (controls.delayPreferencesPastSafety) {
        const realSetTimeout = window.setTimeout.bind(window);
        window.setTimeout = (callback, delay, ...args) => {
          if (delay === 4000 || delay === 10000) {
            window.queueMicrotask(() => callback(...args));
            return 1;
          }
          return realSetTimeout(callback, delay, ...args);
        };
      }

      // Practice's start() guards on window.RealtimeClient; the harness
      // never starts a live take, but keep a no-op so the surface boots.
      // Job-event streams are recorded so an `sse` step can emit into them.
      window.EventSource = class {
        constructor(url) {
          this.url = url;
          this.listeners = {};
          controls.eventSources.push(this);
        }
        addEventListener(type, listener) {
          (this.listeners[type] ||= []).push(listener);
        }
        close() {
          this.closed = true;
        }
      };
    },
  });
  OPEN_WINDOWS.add(dom.window);
  dom.controls = controls;

  await new Promise((resolveLoad) => {
    if (dom.window.document.readyState === "complete") {
      resolveLoad();
    } else {
      dom.window.addEventListener("load", () => resolveLoad(), { once: true });
    }
  });

  // Drain microtasks queued by the startup fetches so the first-visit
  // reveal (state.ready -> render) has run before we serialize.
  await drainMicrotasks(8);

  if (controls.delayPreferencesPastSafety) {
    const home = dom.window.document.getElementById("home-view");
    if (!home || !home.textContent.includes("Preferences unavailable")) {
      throw new Error(
        "Home did not surface the bounded preference error while keeping content gated",
      );
    }
    if (!home.textContent.includes("Reload and try again")) {
      throw new Error("Home preference timeout did not offer a recovery action");
    }
    if (home.textContent.includes("Resonance") || home.textContent.includes("formant disp.")) {
      throw new Error(
        "Home painted default resonance content before persisted preferences settled",
      );
    }
    if (typeof controls.resolvePreferences !== "function") {
      throw new Error("delayed preferences request was not captured by the harness");
    }
    controls.resolvePreferences();
    await drainMicrotasks(8);
  }

  return dom;
}

// Let queued microtasks (the async boot/render chains) settle. setImmediate
// yields a full macrotask turn per round, which drains the microtask queue
// jsdom schedules its fetch/render continuations on.
async function drainMicrotasks(rounds) {
  for (let i = 0; i < rounds; i += 1) {
    await new Promise((r) => setImmediate(r));
  }
}

async function setHashAndWait(window, hash) {
  const target = `#${hash}`;
  if (window.location.hash === target) return;
  const changed = new Promise((resolve) => {
    window.addEventListener("hashchange", resolve, { once: true });
  });
  window.location.hash = hash;
  await changed;
}

// Seed the practice take's state and drive the real finishSession, so the
// post-Stop recap renders from data exactly as a live Stop would — minus
// the un-unit-testable live-mic streaming. Reads practiceTestHooks, which
// practice.ts exports and tests/web_golden/app-entry.ts re-exports.
function renderPracticeSummary(window, seed) {
  const hooks = window.vaTestModules.practiceTestHooks;
  if (!hooks || typeof hooks.finishSession !== "function" || !hooks.state) {
    throw new Error(
      "window.vaTestModules.practiceTestHooks is not exposed — check that " +
        "practice.ts still exports practiceTestHooks with { finishSession, state } " +
        "and that tests/web_golden/app-entry.ts re-exports it.",
    );
  }
  const state = hooks.state;
  // The take's samples and tallies that finishSession + L.summarize read.
  state.pitchSamples = seed.pitchSamples || [];
  state.dispersionSamples = seed.dispersionSamples || [];
  // "target" present-but-null = explicit band-less (tracking-only) profile.
  state.target = "target" in seed ? seed.target : { low: 165, high: 255 };
  state.resonanceTarget = seed.resonanceTarget || null;
  state.targetLoaded = true;
  // finishSession derives duration from startMs/stoppedAtMs (and reports
  // 0:00 when startMs is falsy — the drop-before-start branch). Use a fixed
  // non-zero base so a seeded durationSeconds maps to a real clock value.
  const START_BASE_MS = 1_000_000;
  state.startMs = START_BASE_MS;
  state.stoppedAtMs = START_BASE_MS + (seed.durationSeconds || 0) * 1000;
  state.voicedS = seed.voicedSeconds || 0;
  state.pitchScoredS = seed.pitchScoredSeconds != null
    ? seed.pitchScoredSeconds
    : (seed.voicedSeconds || 0);
  state.inTargetS = seed.inTargetSeconds || 0;
  state.resStableS = seed.resStableSeconds || 0;
  state.resInTargetS = seed.resInTargetSeconds || 0;
  state.heldJobId = seed.heldJobId || null;
  state.exercise = seed.exercise || "";
  state.exercisesById = seed.exercisesById || {};
  hooks.finishSession();
}

// Seed in-flight uploads on the Home surface and drive the SSE-progress row
// patch (M8): the scenario's `homeInflight.jobs` populate state.inflight and a
// full render paints the rows; each `homeInflight.progress` entry then mutates
// its job (as subscribeJob.onProgress would) and calls patchInflightRow — the
// targeted DOM patch that replaced the per-frame full render. Returns are
// asserted so a patch that reports failure (falling back to a full render in
// production) fails the scenario loudly.
function driveHomeInflight(window, seed) {
  const hooks = window.vaTestModules.homeTestHooks;
  if (!hooks || typeof hooks.patchInflightRow !== "function" || !hooks.state) {
    throw new Error(
      "window.vaTestModules.homeTestHooks is not exposed — home.ts must export " +
        "homeTestHooks with { state, render, patchInflightRow }.",
    );
  }
  for (const job of seed.jobs || []) {
    hooks.state.inflight.set(job.id, {
      filename: job.filename,
      status: job.status || "analyzing",
      progress: job.progress || "queued",
      percent: job.percent || 10,
    });
  }
  hooks.render();
  for (const step of seed.progress || []) {
    const entry = hooks.state.inflight.get(step.id);
    if (!entry) throw new Error(`homeInflight.progress names an unknown job: ${step.id}`);
    if (step.progress) entry.progress = step.progress;
    if (step.percent != null) entry.percent = step.percent;
    const patched = hooks.patchInflightRow(step.id);
    if (step.expectPatched !== undefined && patched !== step.expectPatched) {
      throw new Error(
        `patchInflightRow(${step.id}) returned ${patched}, expected ${step.expectPatched}`,
      );
    }
  }
}

// Drive a sequence of realtime packets through the live handlePacket path, so
// the tallies/session-stat DOM update exactly as a live take would — used to
// prove stats accumulate under a faded feedback mode (glance/blind) without any
// microphone. Skips finishSession: this is the *live* half, not the recap.
function drivePracticePackets(window, seed) {
  const hooks = window.vaTestModules.practiceTestHooks;
  if (!hooks || typeof hooks.handlePacket !== "function" || !hooks.state) {
    throw new Error(
      "window.vaTestModules.practiceTestHooks.handlePacket is not exposed — practice.ts " +
        "must export practiceTestHooks with { handlePacket, state }.",
    );
  }
  const state = hooks.state;
  // "target" present-but-null means an explicit band-less (tracking-only)
  // profile — distinct from absent, which seeds the default band.
  state.target = "target" in seed ? seed.target : { low: 165, high: 255 };
  state.resonanceTarget = seed.resonanceTarget || null;
  state.targetLoaded = true;
  // Arm an exercise the way a user would — pick it in the (free-mode)
  // transport select — BEFORE the take goes live: the change handler runs
  // setupExerciseContour, and it refuses picks once a take is running.
  if (seed.exercise) {
    const select = window.document.querySelector("select.sel");
    if (!select) throw new Error("practice exercise select not found for seed.exercise");
    select.value = seed.exercise;
    select.dispatchEvent(new window.Event("change", { bubbles: true }));
  }
  // Mark the take live so renderSessionStats renders values (not the idle
  // "—") — but only when there are packets to drive: an EMPTY packets seed
  // means "the idle surface", which interaction scenarios (post-paint clicks
  // on the guided-session controls) need unlocked, not mid-take.
  if ((seed.packets || []).length) {
    state.running = true;
    state.startMs = 1_000_000;
    // Freeze the scoring bands and their provenance exactly as start() does:
    // every consumer reads the take's frozen pair through takeBands(), and
    // scenarios that mutate the live bands mid-stream (see midStream below)
    // pin that the frozen pair keeps governing scoring AND display.
    if (seed.exercise) hooks.freezeTake();
    else state.take = {
      target: state.target,
      resonanceTarget: state.resonanceTarget,
      targetLoadFailed: state.targetLoadFailed,
    };
  }
  (seed.packets || []).forEach((packet, index) => {
    // Optional mid-stream target refresh: after `afterPackets` packets,
    // mutate the LIVE state exactly as loadTarget's resolution does
    // (activate() fires one on every revisit, so this can land inside any
    // take) — including its aside re-render, so scenarios can pin that the
    // frozen provenance keeps governing what the user sees.
    if (seed.midStream && index === seed.midStream.afterPackets) {
      if ("target" in seed.midStream) state.target = seed.midStream.target;
      if ("resonanceTarget" in seed.midStream) state.resonanceTarget = seed.midStream.resonanceTarget;
      if ("targetLoadFailed" in seed.midStream) state.targetLoadFailed = seed.midStream.targetLoadFailed;
      if (typeof hooks.renderTargetAside === "function") hooks.renderTargetAside();
    }
    hooks.handlePacket(packet);
  });
  // Optional: finish the take so the recap renders from the live-driven
  // tallies (renderPracticeSummary seeds state directly instead; this path
  // is for scenarios where the drive itself is the subject).
  if (seed.finish) {
    state.stoppedAtMs = state.startMs + (seed.durationSeconds || 0) * 1000;
    hooks.finishSession();
    if (seed.expectedSummary) {
      for (const [key, expected] of Object.entries(seed.expectedSummary)) {
        if (state.lastSummary[key] !== expected) throw new Error(key + ': ' + state.lastSummary[key] + ' != ' + expected);
      }
    }
  }
}

// One post-paint scenario step. Each step is an object with one action:
//   { "click": "css selector" }      click (must match, like `clicks`)
//   { "hash": "practice" }           navigate, e.g. away from and back to Home
//   { "call": "reload" }             await home.reload() ("await": false
//                                    starts it without waiting)
//   { "release": "name" }            answer the requests a held route kept
//   { "sse": "url regex", "event": "done", "data": {...}, "repeat": 1 }
//                                    emit an event on the open job streams
//                                    whose URL matches (no data: a dropped
//                                    connection)
//   { "sseClosed": "url regex" }     fail if a matching job stream is open
//   { "upload": ["take.wav"] }       choose these files in Home's upload input
//   { "routes": [...] }              add routes that answer later requests
//   { "waitMs": 1100 }               let real timers run
//   { "markPaint": true }            remember the current Home <main> content
//   { "expectRepaint": false }       fail unless the content was (or was not)
//                                    rebuilt since the last markPaint
async function runStep(window, controls, paint, step, scenarioPath) {
  const firstBlock = () => {
    const main = window.document.querySelector("#home-view main.va-home");
    return main ? main.firstElementChild : null;
  };
  if (step.click) {
    const target = window.document.querySelector(step.click);
    if (!target) throw new Error(`step click matched nothing: ${step.click} in ${scenarioPath}`);
    target.click();
  } else if (step.hash) {
    await setHashAndWait(window, step.hash);
  } else if (step.call === "reload") {
    const reload = window.vaTestModules.home.reload();
    if (step.await !== false) await reload;
  } else if (step.release) {
    const held = controls.held[step.release] || [];
    if (!held.length) throw new Error(`release found no held request: ${step.release} in ${scenarioPath}`);
    delete controls.held[step.release];
    held.forEach((answer) => answer());
  } else if (step.routes) {
    controls.routes.push(...step.routes);
  } else if (step.sse) {
    const sources = controls.eventSources.filter(
      (source) => !source.closed && new RegExp(step.sse).test(source.url),
    );
    if (!sources.length) throw new Error(`sse step found no open stream: ${step.sse} in ${scenarioPath}`);
    for (let i = 0; i < (step.repeat || 1); i += 1) {
      for (const source of sources) {
        const init = "data" in step ? { data: JSON.stringify(step.data) } : {};
        const event = new window.MessageEvent(step.event, init);
        for (const listener of source.listeners[step.event] || []) listener(event);
      }
    }
  } else if (step.sseClosed) {
    const open = controls.eventSources.filter(
      (source) => !source.closed && new RegExp(step.sseClosed).test(source.url),
    );
    if (open.length) throw new Error(`job stream still open: ${step.sseClosed} in ${scenarioPath}`);
  } else if (step.upload) {
    const input = window.document.querySelector("#home-view input[type='file']");
    if (!input) throw new Error(`upload step found no file input in ${scenarioPath}`);
    const files = step.upload.map((name) => new window.File(["RIFF"], name, { type: "audio/wav" }));
    Object.defineProperty(input, "files", { value: files, configurable: true });
    input.dispatchEvent(new window.Event("change"));
  } else if (step.waitMs) {
    await new Promise((resolveWait) => setTimeout(resolveWait, step.waitMs));
  } else if (step.markPaint) {
    paint.main = firstBlock();
    if (!paint.main) throw new Error(`markPaint found no Home content in ${scenarioPath}`);
  } else if ("expectRepaint" in step) {
    const repainted = firstBlock() !== paint.main;
    if (repainted !== step.expectRepaint) {
      throw new Error(
        `expected Home ${step.expectRepaint ? "to" : "not to"} repaint in ${scenarioPath}`,
      );
    }
  } else {
    throw new Error(`unknown scenario step ${JSON.stringify(step)} in ${scenarioPath}`);
  }
  await drainMicrotasks(4);
}

// Render one scenario in its own fresh JSDOM and return the normalized
// serialized DOM of its target view. Throws on a missing target root so
// the caller (main) can fail the whole run — the pytest wrapper treats a
// non-zero exit as a harness failure.
async function renderScenario(scenarioPath) {
  const scenario = JSON.parse(readFileSync(scenarioPath, "utf8"));
  const view = scenario.view || "home";

  const bodies = defaultBootBodies();
  Object.assign(bodies, scenario.fetch || {});

  const options = {
    delayPreferencesPastSafety: scenario.delayPreferencesPastSafety,
    routes: [...(scenario.routes || [])],
    expectConsole: scenario.expectConsole || [],
  };
  if ("confirm" in scenario) options.confirm = scenario.confirm;
  const dom = await buildJsdom(bodies, options);
  const { window } = dom;
  try {
    if (view === "practice") {
      await setHashAndWait(window, "practice");
      window.vaTestModules.practice.activate();
      await drainMicrotasks(8);
      // A scenario with `packets` drives the live path (feedback-mode tests);
      // otherwise it seeds the post-Stop recap via finishSession.
      if (scenario.practice && Array.isArray(scenario.practice.packets)) {
        drivePracticePackets(window, scenario.practice);
      } else {
        renderPracticeSummary(window, scenario.practice || {});
      }
      await drainMicrotasks(3);
    } else {
      // Home boots on the default (empty) hash; re-activate so the seeded
      // fetch bodies repaint deterministically regardless of boot timing.
      await setHashAndWait(window, "home");
      window.vaTestModules.home.activate();
      await drainMicrotasks(8);
      // Optional: seed in-flight uploads and drive the SSE-progress row patch.
      if (scenario.homeInflight) {
        driveHomeInflight(window, scenario.homeInflight);
        await drainMicrotasks(3);
      }
    }

    // Optional post-paint clicks: each selector must match (a selector that
    // matches nothing means the scenario drifted from the DOM it thinks it is
    // driving — fail loudly, same contract as the fetch-stub routes).
    for (const selector of scenario.clicks || []) {
      const target = window.document.querySelector(selector);
      if (!target) {
        throw new Error(
          `clicks selector matched nothing: ${selector} in ${scenarioPath}`,
        );
      }
      target.click();
      await drainMicrotasks(3);
    }

    const paint = { main: null };
    for (const step of scenario.steps || []) {
      await runStep(window, dom.controls, paint, step, scenarioPath);
    }
    for (const needle of dom.controls.expectConsole) {
      if (!dom.controls.seenConsole.has(needle)) {
        throw new Error(`expected console output never appeared: ${needle} in ${scenarioPath}`);
      }
    }

    const rootId = view === "practice" ? "practice-view" : "home-view";
    const root = window.document.getElementById(rootId);
    if (!root) {
      throw new Error(`#${rootId} not found in DOM for ${scenarioPath}`);
    }
    return serialize(root);
  } finally {
    closeWindow(window);
  }
}

async function main() {
  const scenarioPaths = process.argv.slice(2);
  if (scenarioPaths.length === 0) {
    process.stderr.write(
      "usage: node home_render.mjs <scenario1.json> [scenario2.json ...]\n",
    );
    process.exit(2);
  }

  // Render sequentially — each scenario gets its own fresh JSDOM built and
  // awaited in order, so cross-scenario state cannot leak (same isolation
  // the old process-per-scenario model gave, minus the repeated boot cost).
  const results = {};
  for (const scenarioPath of scenarioPaths) {
    const name = basename(scenarioPath);
    results[name] = await renderScenario(scenarioPath);
  }

  await writeStdout(JSON.stringify(results));
}

main().catch((err) => {
  closeAllWindows();
  process.stderr.write(`harness failed: ${err.stack || err.message}\n`);
  process.exit(1);
});
