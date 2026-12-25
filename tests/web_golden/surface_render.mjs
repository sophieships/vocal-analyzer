// jsdom harness for the Progress / Practice DOM render tests.
//
// Usage: node surface_render.mjs <scenario1.json> [scenario2.json ...]
// Renders each scenario in its own fresh JSDOM (sequentially, so the
// per-scenario isolation the tests rely on is preserved) and writes a
// single JSON object to stdout mapping each scenario's basename to the
// normalized serialized DOM of its target view (#progress-view or
// #practice-view). One process still amortizes jsdom startup, while every
// scenario window is closed after serialization so app timers cannot keep
// the process alive.
//
// Sibling to render.mjs (the analyzer dashboard golden). Where that
// harness drives one fixed renderer (renderResultPayload), this
// one boots the same shell but is *scenario-driven*: a JSON file seeds
// the boot-time fetch responses (so progress.ts loads real sessions and
// practice records) and selects which surface to serialize. The Practice
// post-stop summary scenario additionally seeds the practice take's
// samples and drives the real finishSession via its test hook, exercising
// the post-Stop recap DOM without any live-mic streaming.
//
// A scenario file looks like:
//   {
//     "view": "progress" | "practice",
//     "fetch": { "sessions": {...}, "practiceRecords": {...}, ... },
//     "practice": { ...seed for the post-stop summary... },  // view=practice
//     "clicks": ["css selector", ...]  // optional: clicked in order after the
//                                      // surface paints, so a scenario can
//                                      // drive interactive render branches
//                                      // (e.g. expanding a practice cluster)
//     "routes": [{ "method": "DELETE", "url": "/api/v1/sessions/s1",
//                  "status": 204, "body": {...} }],  // optional, see scenario-fetch.mjs
//     A step {"undo": "expire"} fires the undo bar's 8 s timer, so a deferred
//     delete is sent; {"undo": "click"} presses the bar's Undo.
//     "offline": true,                // optional: navigator.onLine reads false
//     "withDialog": true,             // optional: serialize the open dialog after the view
//     "withFocus": true,              // optional: append the focused control's name
//     "expectConsole": ["substring"], // optional: warnings the scenario must emit
//     "steps": [...]                  // optional: run after clicks, see runStep
//   }

import { readFileSync } from 'node:fs';
import { basename } from 'node:path';

import { VirtualConsole } from 'jsdom';

import {
  bootAppShell,
  exitOnUnhandledRejection,
  holdTimeouts,
  installClock,
} from './app-shell.mjs';
import { defaultBootBodies } from './boot-fetch.mjs';
import { makeFetchStub } from './scenario-fetch.mjs';
import { drivePracticePackets, renderPracticeSummary } from './practice-seed.mjs';
import { serialize } from './serialize.mjs';

exitOnUnhandledRejection();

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

async function buildJsdom(bodies, options = {}, view = 'progress') {
  const controls = {
    offline: Boolean(options.offline),
    routes: options.routes || [],
    held: {},
    eventSources: [],
    // The undo bar's 8 s timers (pending-deletes.ts), fired by an undo step.
    undoTimers: null,
    expectConsole: options.expectConsole || [],
    seenConsole: new Set(),
  };
  // Warnings the scenario declares as expected are recorded, not failures.
  const expected = (args) => {
    const text = args.map(String).join(' ');
    const match = controls.expectConsole.find((needle) => text.includes(needle));
    if (match) controls.seenConsole.add(match);
    return Boolean(match);
  };
  const virtualConsole = new VirtualConsole();
  // Any error-class signal from the page fails the run (the pytest wrapper
  // treats stderr output as a failure), so a console.warn from a broken
  // boot fetch or a script-load error cannot pass silently.
  virtualConsole.on('jsdomError', (err) => {
    process.stderr.write(`[jsdom] ${err.message}\n`);
  });
  virtualConsole.on('error', (...args) => {
    if (expected(args)) return;
    process.stderr.write(`[console.error] ${args.map(String).join(' ')}\n`);
  });
  virtualConsole.on('warn', (...args) => {
    if (expected(args)) return;
    process.stderr.write(`[console.warn] ${args.map(String).join(' ')}\n`);
  });

  const dom = await bootAppShell({
    // Boot on the scenario's view, so the other pages stay idle and nothing else reads the bodies.
    url: `http://localhost/index.html#${view}`,
    virtualConsole,
    beforeParse(window) {
      // Freeze time so dateLabel()/"This month" formatting is deterministic.
      const FROZEN_NOW = Date.UTC(2026, 0, 15, 12, 0, 0);
      installClock(window, () => FROZEN_NOW);
      window.fetch = makeFetchStub(bodies, controls);
      // jsdom has no structuredClone; the preferences store clones the
      // document for optimistic writes.
      window.structuredClone = structuredClone;
      // `"offline": true` reports the browser offline, so the server build cannot send a delete.
      if (controls.offline) Object.defineProperty(window.navigator, 'onLine', { get: () => false });
      controls.undoTimers = holdTimeouts(window, 8000);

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

  // Drain microtasks queued by the startup fetches so the first-visit
  // reveal (state.ready -> render) has run before we serialize.
  await drainMicrotasks(8);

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
    window.addEventListener('hashchange', resolve, { once: true });
  });
  window.location.hash = hash;
  await changed;
}

// One post-paint scenario step. Each step is an object with one action:
//   { "click": "css selector" }      click (must match, like `clicks`)
//   { "hash": "practice" }           navigate, e.g. away from and back to Progress
//   { "call": "reload" }             await progress.reload() ("await": false
//                                    starts it without waiting)
//   { "release": "name" }            answer the requests a held route kept
//   { "sse": "url regex", "event": "done", "data": {...}, "repeat": 1 }
//                                    emit an event on the open job streams
//                                    whose URL matches (no data: a dropped
//                                    connection)
//   { "sseClosed": "url regex" }     fail if a matching job stream is open
//   { "upload": ["take.wav"] }       choose these files in Recordings' upload input
//   { "routes": [...] }              add routes that answer later requests
//   { "waitMs": 1100 }               let real timers run
//   { "throwOnce": "studioLibrary.refresh", "message": "..." }
//                                    make the next call of this exported
//                                    module function throw, then restore it
//   { "markPaint": true }            remember the current Progress <main> content
//   { "press": "css selector" }      focus the control, then click it, as a keyboard press does
//   { "expectFocus": "30 days" }     fail unless focus is on the control with this text
//   { "expectRepaint": false }       fail unless the content was (or was not)
//                                    rebuilt since the last markPaint
async function runStep(window, controls, paint, step, scenarioPath) {
  const firstBlock = () => {
    const main = window.document.querySelector('#progress-view main.va-progress');
    return main ? main.firstElementChild : null;
  };
  if (step.click) {
    const target = window.document.querySelector(step.click);
    if (!target) throw new Error(`step click matched nothing: ${step.click} in ${scenarioPath}`);
    target.click();
  } else if (step.press) {
    const target = window.document.querySelector(step.press);
    if (!target) throw new Error(`step press matched nothing: ${step.press} in ${scenarioPath}`);
    target.focus();
    target.click();
  } else if (step.expectFocus) {
    const focused = window.document.activeElement.textContent;
    if (focused !== step.expectFocus)
      throw new Error(`expected focus on ${step.expectFocus}, not ${focused.slice(0, 40)}`);
  } else if (step.hash) {
    await setHashAndWait(window, step.hash);
  } else if (step.call === 'reload') {
    const reload = window.vaTestModules.progress.reload();
    if (step.await !== false) await reload;
  } else if (step.release) {
    const held = controls.held[step.release] || [];
    if (!held.length)
      throw new Error(`release found no held request: ${step.release} in ${scenarioPath}`);
    delete controls.held[step.release];
    held.forEach((answer) => answer());
  } else if (step.undo === 'expire') {
    const timers = [...controls.undoTimers.values()];
    if (!timers.length) throw new Error(`undo expire found no pending delete in ${scenarioPath}`);
    controls.undoTimers.clear();
    timers.forEach((fire) => fire());
  } else if (step.undo === 'click') {
    const button = window.document.querySelector('.va-undo:not([hidden]) button');
    if (!button) throw new Error(`undo click found no undo bar in ${scenarioPath}`);
    button.click();
  } else if (step.routes) {
    controls.routes.push(...step.routes);
  } else if (step.sse) {
    const sources = controls.eventSources.filter(
      (source) => !source.closed && new RegExp(step.sse).test(source.url)
    );
    if (!sources.length)
      throw new Error(`sse step found no open stream: ${step.sse} in ${scenarioPath}`);
    for (let i = 0; i < (step.repeat || 1); i += 1) {
      for (const source of sources) {
        const init = 'data' in step ? { data: JSON.stringify(step.data) } : {};
        const event = new window.MessageEvent(step.event, init);
        for (const listener of source.listeners[step.event] || []) listener(event);
      }
    }
  } else if (step.sseClosed) {
    const open = controls.eventSources.filter(
      (source) => !source.closed && new RegExp(step.sseClosed).test(source.url)
    );
    if (open.length) throw new Error(`job stream still open: ${step.sseClosed} in ${scenarioPath}`);
  } else if (step.upload) {
    const input = window.document.getElementById('file-input');
    if (!input) throw new Error(`upload step found no file input in ${scenarioPath}`);
    const files = step.upload.map((name) => new window.File(['RIFF'], name, { type: 'audio/wav' }));
    Object.defineProperty(input, 'files', { value: files, configurable: true });
    input.dispatchEvent(new window.Event('change'));
  } else if (step.throwOnce) {
    const [moduleName, fnName] = step.throwOnce.split('.');
    const target = window.vaTestModules[moduleName];
    if (!target || typeof target[fnName] !== 'function') {
      throw new Error(`throwOnce names no exported function: ${step.throwOnce} in ${scenarioPath}`);
    }
    const original = target[fnName];
    target[fnName] = () => {
      target[fnName] = original;
      throw new Error(step.message);
    };
  } else if (step.waitMs) {
    await new Promise((resolveWait) => setTimeout(resolveWait, step.waitMs));
  } else if (step.markPaint) {
    paint.main = firstBlock();
    if (!paint.main) throw new Error(`markPaint found no Progress content in ${scenarioPath}`);
  } else if ('expectRepaint' in step) {
    const repainted = firstBlock() !== paint.main;
    if (repainted !== step.expectRepaint) {
      throw new Error(
        `expected Progress ${step.expectRepaint ? 'to' : 'not to'} repaint in ${scenarioPath}`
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
  const scenario = JSON.parse(readFileSync(scenarioPath, 'utf8'));
  const view = scenario.view || 'progress';

  const bodies = defaultBootBodies();
  Object.assign(bodies, scenario.fetch || {});

  const options = {
    offline: scenario.offline,
    routes: [...(scenario.routes || [])],
    expectConsole: scenario.expectConsole || [],
  };
  const dom = await buildJsdom(bodies, options, view);
  const { window } = dom;
  try {
    if (view === 'practice') {
      await setHashAndWait(window, 'practice');
      window.vaTestModules.practice.activate();
      await drainMicrotasks(8);
      // A scenario with `packets` drives the live path (feedback-mode tests);
      // otherwise it seeds the post-Stop recap via finishSession.
      if (scenario.practice && Array.isArray(scenario.practice.packets)) {
        await drivePracticePackets(window, scenario.practice);
      } else {
        await renderPracticeSummary(window, scenario.practice || {});
      }
      await drainMicrotasks(3);
    } else {
      // Re-activate Progress so the seeded fetch bodies repaint deterministically regardless of
      // boot timing.
      await setHashAndWait(window, 'progress');
      window.vaTestModules.progress.activate();
      await drainMicrotasks(8);
    }

    // Optional post-paint clicks: each selector must match (a selector that
    // matches nothing means the scenario drifted from the DOM it thinks it is
    // driving — fail loudly, same contract as the fetch-stub routes).
    for (const selector of scenario.clicks || []) {
      const target = window.document.querySelector(selector);
      if (!target) {
        throw new Error(`clicks selector matched nothing: ${selector} in ${scenarioPath}`);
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

    const rootId = view === 'practice' ? 'practice-view' : 'progress-view';
    const root = window.document.getElementById(rootId);
    if (!root) {
      throw new Error(`#${rootId} not found in DOM for ${scenarioPath}`);
    }
    let html = serialize(root);
    // `"withDialog": true` appends the open dialog (a sheet sits outside the view).
    if (scenario.withDialog) {
      const dialog = window.document.querySelector('dialog[open]');
      if (!dialog) throw new Error(`withDialog found no open dialog in ${scenarioPath}`);
      html += serialize(dialog);
    }
    // `"withFocus": true` appends the focused control's accessible name.
    if (scenario.withFocus) {
      const focused = window.document.activeElement;
      const name = focused && (focused.getAttribute('aria-label') || focused.textContent.trim());
      const text = String(name || focused?.tagName || 'none')
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;');
      html += `<p data-harness-focus="">${text}</p>`;
    }
    return html;
  } finally {
    closeWindow(window);
  }
}

async function main() {
  const scenarioPaths = process.argv.slice(2);
  if (scenarioPaths.length === 0) {
    process.stderr.write('usage: node surface_render.mjs <scenario1.json> [scenario2.json ...]\n');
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
