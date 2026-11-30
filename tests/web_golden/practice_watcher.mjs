// jsdom harness for the Practice saved-analysis watcher behavioral test.
//
// Usage: node practice_watcher.mjs
// Boots the Practice surface in jsdom (from the real index.html and the
// bundled application), then drives watchSavedAnalysis() through each exhaustion->probe
// outcome and the superseded-watcher guard, writing a JSON object to stdout
// mapping each case name to the saved take's notice (kind, title, caption). The pytest wrapper
// (tests/test_web/test_practice_watcher_js.py) asserts the per-case text, so a
// logic inversion (e.g. swapping the ready and failed notices) fails the suite.
//
// Sibling to surface_render.mjs (the Progress/Practice DOM snapshot harness). Where
// that one serializes static DOM, this one is *event-driven*: a capturing
// fake EventSource lets the test force SSE reconnect exhaustion, and a
// programmable /jobs/{id} probe route lets it drive the probe to done / error
// / still-running / 404 / network-error / hung outcomes. Each case builds its
// own fresh JSDOM so the module-level watcher state cannot leak between cases
// (except the superseded case, which deliberately drives two takes in one).

import { VirtualConsole } from 'jsdom';

import { bootAppShell, exitOnUnhandledRejection } from './app-shell.mjs';
import { bootBodyKey, defaultBootBodies, jsonResponse } from './boot-fetch.mjs';

exitOnUnhandledRejection();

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

// Route the boot GETs to canned bodies and every GET /jobs/{id} probe to a
// per-job responder the test installs. A responder returns a Response, or a
// Promise (so the superseded/hung cases can defer or hang the probe).
function makeFetchStub(bodies, probeResponders) {
  // GET /api/v1/jobs/{id} — the probe. Not /events (EventSource), /audio, or
  // /analyze (POST). The id is captured so the responder map is keyed by it.
  const probePattern = /\/api\/v1\/jobs\/([^/?]+)$/;

  return async (input, init) => {
    const url = typeof input === 'string' ? input : input.url;
    const probeMatch = url.match(probePattern);
    if (probeMatch) {
      const jobId = probeMatch[1];
      const responder = probeResponders[jobId];
      if (!responder) {
        throw new Error(`no probe responder installed for job ${jobId} (${url})`);
      }
      const response = await responder(init || {});
      if (!response.ok) return response;
      return jsonResponse({ id: jobId, ...(await response.json()) });
    }
    const key = bootBodyKey(url);
    if (key) return jsonResponse(bodies[key]);
    throw new Error(`harness fetch stub has no route for ${url}`);
  };
}

// Build a fresh JSDOM with the Practice surface activated. `sources` collects
// every fake EventSource so a case can drive frames into the watcher's stream;
// `probeResponders` is the job-id -> responder map the fetch stub consults.
async function buildPractice(sources, probeResponders) {
  const bodies = defaultBootBodies();
  const virtualConsole = new VirtualConsole();
  // Fail on script-load / console.error, but NOT on console.warn: the probe's
  // network-error and abort paths warn by design, and this harness exists to
  // drive exactly those paths.
  virtualConsole.on('jsdomError', (err) => {
    process.stderr.write(`[jsdom] ${err.message}\n`);
  });
  virtualConsole.on('error', (...args) => {
    process.stderr.write(`[console.error] ${args.map(String).join(' ')}\n`);
  });

  const dom = await bootAppShell({
    virtualConsole,
    beforeParse(window) {
      window.fetch = makeFetchStub(bodies, probeResponders);

      // Capturing EventSource: record every instance and expose emit() so the
      // test can push SSE frames (the application's job watcher reads {data} off the event).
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
  await drainMicrotasks(8);

  const { window } = dom;
  window.location.hash = 'practice';
  window.vaTestModules.practice.activate();
  await drainMicrotasks(8);

  const hooks = window.vaTestModules.practiceTestHooks;
  if (!hooks || typeof hooks.watchSavedAnalysis !== 'function' || !hooks.ui) {
    throw new Error(
      'window.vaTestModules.practiceTestHooks.watchSavedAnalysis / ui not exposed — the ' +
        'test hook at the end of practice module must export them.'
    );
  }
  return { window, hooks };
}

// The saved take's notice in Practice's notice slot as "kind | title | caption", or null.
function savedNotice(hooks) {
  const node = hooks.ui.noticeSlot.querySelector('.va-notice');
  if (!node) return null;
  const kind = [...node.classList]
    .find((c) => c.startsWith('va-notice--'))
    .slice('va-notice--'.length);
  const part = (name) => node.querySelector('.va-notice__' + name)?.textContent ?? '';
  return [kind, part('title'), part('caption')].join(' | ');
}

function progressFrame(phase, fraction) {
  return JSON.stringify({ phase, fraction, message: phase, filename: null });
}

async function drainMicrotasks(rounds) {
  for (let i = 0; i < rounds; i += 1) {
    await new Promise((r) => setImmediate(r));
  }
}

// The application's job watcher caps native reconnects at 10; the 11th payload-less error
// crosses the cap and fires onError({exhausted:true}).
function exhaust(source) {
  for (let i = 0; i < 11; i += 1) source.emit('error', undefined);
}

function findSource(sources, jobId) {
  const src = sources.find((s) => s.url && s.url.includes('/jobs/' + jobId + '/events'));
  if (!src) throw new Error(`no EventSource opened for job ${jobId}`);
  return src;
}

// Drive one exhaustion->probe outcome: install the probe responder, start the
// watcher, exhaust its SSE stream, let the probe settle, and return the notice.
async function driveOutcome(jobId, responder) {
  const sources = [];
  const probeResponders = { [jobId]: responder };
  const { hooks } = await buildPractice(sources, probeResponders);
  hooks.watchSavedAnalysis(jobId, 'Free practice');
  exhaust(findSource(sources, jobId));
  await drainMicrotasks(8);
  return savedNotice(hooks);
}

// Drive a *direct* SSE terminal frame (the common case — the stream reports the
// terminal state itself, no reconnect exhaustion / probe). No probe responder
// is installed, so an accidental probe throws and fails the run.
async function driveDirectFrame(jobId, frameName, frameData) {
  const sources = [];
  const { hooks } = await buildPractice(sources, {});
  hooks.watchSavedAnalysis(jobId, 'Free practice');
  findSource(sources, jobId).emit(frameName, frameData);
  await drainMicrotasks(4);
  return savedNotice(hooks);
}

// A probe that finds the job still running follows it again on a new stream; a second
// exhaustion with the job still running ends on the refresh hint.
async function driveStillRunning() {
  const sources = [];
  const { hooks } = await buildPractice(sources, {
    running: () => jsonResponse({ status: 'analyzing' }),
  });
  hooks.watchSavedAnalysis('running', 'Free practice');
  exhaust(findSource(sources, 'running'));
  await drainMicrotasks(8);
  const streams = sources.filter((s) => s.url.includes('/jobs/running/events'));
  const reconnected = {
    notice: savedNotice(hooks),
    streams: streams.length,
    firstClosed: streams[0].closed,
  };
  exhaust(streams[streams.length - 1]);
  await drainMicrotasks(8);
  return { reconnected, after: savedNotice(hooks) };
}

// The superseded-watcher guard: take A's watcher exhausts and its probe is in
// flight when take B's Save starts a new watcher. When A's probe finally
// resolves "done", the per-take generation token must stop it from clobbering
// take B's notice, which B's own progress frame has moved to step 2.
async function driveSuperseded() {
  const sources = [];
  let resolveProbeA;
  const probeResponders = {
    A: () =>
      new Promise((res) => {
        resolveProbeA = res;
      }),
    B: () => jsonResponse({ status: 'analyzing' }),
  };
  const { hooks } = await buildPractice(sources, probeResponders);

  // Take A: start the watcher, exhaust it so its probe fires (and hangs,
  // unresolved). The notice now reads A's "checking…".
  hooks.watchSavedAnalysis('A', 'Free practice');
  exhaust(findSource(sources, 'A'));
  await drainMicrotasks(4);

  // Take B: a new Save supersedes A, and B reaches transcribing.
  hooks.watchSavedAnalysis('B', 'Free practice');
  findSource(sources, 'B').emit('progress', progressFrame('transcribing', 0.35));
  await drainMicrotasks(2);

  // A's probe finally resolves "done" — its ready notice must NO-OP under the
  // generation guard, leaving take B's notice intact.
  resolveProbeA(jsonResponse({ status: 'done' }));
  await drainMicrotasks(8);
  return {
    notice: savedNotice(hooks),
    count: hooks.ui.noticeSlot.querySelectorAll('.va-notice').length,
  };
}

// An unavailable watcher transport reports the existing refresh hint.
async function driveWatchJobFailure() {
  const sources = [];
  const { window, hooks } = await buildPractice(sources, {});
  window.vaTestModules.application.watchJob = () => {
    throw new Error('Watcher unavailable');
  };
  hooks.watchSavedAnalysis('nowatch', 'Free practice');
  await drainMicrotasks(2);
  return savedNotice(hooks);
}

async function driveReadyFailedRefresh(refresh) {
  const sources = [];
  const { window, hooks } = await buildPractice(sources, {
    thrower: () => jsonResponse({ status: 'done' }),
  });
  window.vaTestModules.studioLibrary.refresh = refresh;
  hooks.watchSavedAnalysis('thrower', 'Free practice');
  exhaust(findSource(sources, 'thrower'));
  await drainMicrotasks(8);
  return savedNotice(hooks);
}

// The superseded guard against a *live* (not-yet-exhausted) take A: Recordings
// still follows A on its one stream after B's Save, and A's late "done" frame
// must not clobber B's notice. Returns the notice and whether A's stream stayed
// open until its done.
async function driveSupersededLive() {
  const sources = [];
  const { hooks } = await buildPractice(sources, {});

  hooks.watchSavedAnalysis('liveA', 'Free practice');
  const sourceA = findSource(sources, 'liveA');
  await drainMicrotasks(2);

  // Take B supersedes A while A is still streaming, and B reaches transcribing.
  hooks.watchSavedAnalysis('liveB', 'Free practice');
  findSource(sources, 'liveB').emit('progress', progressFrame('transcribing', 0.35));
  await drainMicrotasks(2);

  const openWhileRunning = !sourceA.closed;
  // A's late "done" reaches the queue, which closes A's stream; B's notice stays.
  sourceA.emit('done', JSON.stringify({ job_id: 'liveA' }));
  await drainMicrotasks(4);
  return { notice: savedNotice(hooks), openWhileRunning, closedAfterDone: sourceA.closed };
}

// A hung probe: the responder never resolves except on abort. Intercept the
// probe's deadline deterministically, so no real timer races the microtask drain.
async function driveHung() {
  const sources = [];
  const probeResponders = { hung: () => new Promise(() => {}) };
  const { window, hooks } = await buildPractice(sources, probeResponders);
  // Capture the probe's timeout callback instead of scheduling it, so the test
  // controls exactly when the 10s abort fires.
  const realSetTimeout = window.setTimeout.bind(window);
  let abortTimer = null;
  let checking = null;
  window.setTimeout = (fn, ms) => {
    if (ms === 10000) {
      abortTimer = fn;
      return -1;
    }
    return realSetTimeout(fn, ms);
  };
  try {
    hooks.watchSavedAnalysis('hung', 'Free practice');
    exhaust(findSource(sources, 'hung'));
    await drainMicrotasks(2); // let the probe fetch start and hang
    checking = savedNotice(hooks);
    if (typeof abortTimer !== 'function') {
      throw new Error('the saved-analysis probe did not arm a 10s timeout timer');
    }
    abortTimer(); // fire the timeout -> the probe deadline
    await drainMicrotasks(8);
  } finally {
    window.setTimeout = realSetTimeout;
  }
  return { checking, after: savedNotice(hooks) };
}

async function main() {
  let payload;
  try {
    const results = {};
    // Direct SSE terminal frames — the common case (no exhaustion / probe).
    results.sse_done = await driveDirectFrame('sdone', 'done', JSON.stringify({ job_id: 'sdone' }));
    results.sse_error = await driveDirectFrame(
      'serr',
      'error',
      JSON.stringify({ code: 'boom', message: 'Transcription failed' })
    );
    // Exhaustion -> probe outcomes.
    results.ready = await driveOutcome('ready', () => jsonResponse({ status: 'done' }));
    results.failed = await driveOutcome('failed', () => jsonResponse({ status: 'error' }));
    results.still_running = await driveStillRunning();
    results.http_500 = await driveOutcome('srverr', () =>
      jsonResponse({ code: 'INTERNAL_ERROR', message: 'boom' }, 500)
    );
    results.probe_error = await driveOutcome('neterr', () =>
      Promise.reject(new Error('network down'))
    );
    results.gone_404 = await driveOutcome('gone', () =>
      jsonResponse({ code: 'NOT_FOUND', message: 'not found' }, 404)
    );
    results.hung_timeout = await driveHung();
    results.watchjob_failure = await driveWatchJobFailure();
    results.ready_throwing_refresh = await driveReadyFailedRefresh(() => {
      throw new Error('library repaint boom');
    });
    results.ready_rejecting_refresh = await driveReadyFailedRefresh(async () => {
      throw new Error('library refresh failed');
    });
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
