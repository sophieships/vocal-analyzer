// jsdom harness for the Practice take lifecycle behaviour tests.
//
// Usage: node practice_flow.mjs
// Boots the real Practice surface in jsdom and drives it the way a user and
// the realtime transport would: button clicks, select changes, hash
// navigation, and the realtime client's callbacks (onStarted, onPacket,
// onStopped, onDiscarded, onError, onStatus) delivered by a fake client the
// harness installs in place of realtimeClient.create. The application
// operations Practice calls (targets, exercises, preferences, held-job
// submit/delete, practice-record create, job watch) are replaced with
// recording fakes, so a case can assert what was sent and control what comes
// back. Each case runs in its own fresh JSDOM and returns a JSON-able object
// of what the user would see (text, visibility, disabled state) plus the
// recorded calls; tests/test_web/test_practice_flow_js.py asserts on it.
//
// Sibling to home_render.mjs (Home/Practice DOM rendered from seeded state)
// and practice_watcher.mjs (the saved-analysis SSE watcher).

import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

import { IDBFactory } from "fake-indexeddb";
import { VirtualConsole } from "jsdom";

import { bootAppShell, exitOnUnhandledRejection, installClock } from "./app-shell.mjs";
import { bootBodyKey, defaultBootBodies, jsonResponse } from "./boot-fetch.mjs";

exitOnUnhandledRejection();

const HERE = dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = resolve(HERE, "..", "..");
// The guided-ladder exercise library (four exercises, one per stage kind, and
// a four-stage session plan) shared with the home_render scenarios.
const GUIDED_EXERCISES = JSON.parse(readFileSync(
  resolve(REPO_ROOT, "tests/fixtures/web/home_practice/practice_guided_ladder.json"), "utf8",
)).fetch.exercises;
// A saved report as a backup carries it; the exercise library reads only its analysis.
const SAVED_REPORT = {
  analysis: {
    audio_info: { duration_seconds: 1, sample_rate: 16000, num_channels: 1, file_path: "voice.wav" },
    pitch: { mean: 200, median: 200, min: 180, max: 220, std_dev: 10, range: 40, percentage_voiced: 1 },
    formants: {}, harmonicity: { mean_hnr_db: null }, spectral_tilt: null,
  },
  timeline: { duration: 1, pitch_contour: [[0, null]], formant_tracks: [], intensity_contour: [], waveform_samples: [], waveform_sample_rate: 4000 },
  metrics: [],
};
const OPEN_WINDOWS = new Set();

function deferred() {
  let resolveIt;
  let rejectIt;
  const promise = new Promise((res, rej) => { resolveIt = res; rejectIt = rej; });
  return { promise, resolve: resolveIt, reject: rejectIt };
}

async function drain(rounds = 20) {
  for (let i = 0; i < rounds; i += 1) await new Promise((r) => setImmediate(r));
}

// The fake realtime client: records start options and stop calls, and exposes
// the callbacks Practice registered so a case can deliver transport events.
class FakeClient {
  constructor(callbacks) {
    this.cb = callbacks;
    this.starts = [];
    this.captureClock = { now: () => 0 };
    this.stops = 0;
    this.startResult = Promise.resolve();
  }
  start(options) {
    this.starts.push(options);
    return this.startResult;
  }
  stop() { this.stops += 1; }
  discard() {}
  getState() { return "idle"; }
}

// Boot the shell, replace Practice's collaborators with recording fakes, and
// navigate to #practice. `options.bodies` overrides boot fetch bodies;
// `options.pendingPreferences` holds the preferences GET until
// ctx.resolvePreferences(); `options.application(M, window)` returns the application
// to install; `options.ops` overrides individual application operations
// before Practice activates.
async function boot(options = {}) {
  const bodies = defaultBootBodies();
  Object.assign(bodies, options.bodies || {});
  const clock = { now: Date.UTC(2026, 0, 15, 12, 0, 0) };
  const logs = [];
  const preferencesGate = deferred();
  const virtualConsole = new VirtualConsole();
  virtualConsole.on("jsdomError", (err) => process.stderr.write(`[jsdom] ${err.message}\n`));
  // Practice logs expected failures (a failed save, delete or load) at warn
  // or error severity; each case asserts the logs it expects.
  virtualConsole.on("error", (...args) => logs.push(["error", args.map(String).join(" ")]));
  virtualConsole.on("warn", (...args) => logs.push(["warn", args.map(String).join(" ")]));

  const dom = await bootAppShell({
    virtualConsole,
    beforeParse(window) {
      installClock(window, () => clock.now);
      // jsdom lacks structuredClone; the preference store clones through it.
      window.structuredClone = structuredClone;
      window.EventSource = class { addEventListener() {} close() {} };
      window.fetch = async (input, init) => {
        const url = typeof input === "string" ? input : input.url;
        const method = (init && init.method) || "GET";
        if (method !== "GET") throw new Error(`unexpected ${method} ${url} through fetch`);
        const key = bootBodyKey(url);
        if (!key) throw new Error(`harness fetch stub has no route for ${url}`);
        if (key === "preferences" && options.pendingPreferences) {
          await preferencesGate.promise;
        }
        return jsonResponse(bodies[key]);
      };
    },
  });
  const { window } = dom;
  OPEN_WINDOWS.add(window);
  await drain(8);

  const M = window.vaTestModules;
  if (options.application) M.installApplication(await options.application(M, window));
  const calls = [];
  const clients = [];
  const record = (op, fn) => (...args) => {
    calls.push({ op, args: JSON.parse(JSON.stringify(args)) });
    return fn(...args);
  };
  const watchers = [];
  const application = M.application;
  const ops = {
    submitHeldJob: (id) => Promise.resolve({ job_id: id }),
    hasAnalysis: () => Promise.resolve(true),
    finalizeRecording: () => Promise.resolve({ job_id: "recovered-job" }),
    createPracticeRecord: (body) => Promise.resolve({ ...body, id: body.record_id }),
    deleteSession: () => Promise.resolve(),
    jobAudio: (id) => Promise.resolve({ url: `blob:${id}`, release() {} }),
    // The native server by default; `environment` picks the browser build,
    // where live capture waits for a running analysis.
    getCapabilities: () => Promise.resolve({
      environment: options.environment || "http", analysis: true, live: true, cancel: false, optional: {},
    }),
    // The fake server applies a PATCH to its stored preferences, which later
    // GETs answer from.
    patchPreferences: (patch) => {
      bodies.preferences = mergePrefs(bodies.preferences, patch);
      return Promise.resolve(JSON.parse(JSON.stringify(bodies.preferences)));
    },
    ...(options.ops || {}),
  };
  for (const [name, fn] of Object.entries(ops)) application[name] = record(name, fn);
  application.watchJob = (jobId, onEvent) => {
    const watcher = { jobId, onEvent, closed: false, close() { this.closed = true; } };
    watchers.push(watcher);
    return watcher;
  };
  const startResults = [];
  M.realtimeClient.create = (callbacks) => {
    const client = new FakeClient(callbacks);
    if (startResults.length) client.startResult = startResults.shift();
    clients.push(client);
    return client;
  };
  // The shared realtime config enables every realtime metric.
  M.app.getRealtimeConfig = async () => ({
    schema_version: "realtime-config-v1",
    enabled_metrics: ["levels", "pitch", "rolling_pitch", "sibilants", "quality", "resonance"],
  });
  const refreshes = { home: 0, studio: 0 };
  M.home.reload = () => { refreshes.home += 1; };
  M.studioLibrary.refresh = () => { refreshes.studio += 1; };

  // The 4 s first-paint safety timer: captured so a case can fire it.
  const safetyTimers = [];
  const realSetTimeout = window.setTimeout.bind(window);
  window.setTimeout = (callback, delay, ...args) => {
    if (delay === 4000) {
      safetyTimers.push(() => callback(...args));
      return 0;
    }
    return realSetTimeout(callback, delay, ...args);
  };

  const hooks = M.practiceTestHooks;
  const ctx = {
    window, M, hooks, ui: hooks.ui, state: hooks.state, calls, clients, watchers, logs,
    refreshes, clock, safetyTimers, startResults, bodies,
    resolvePreferences: () => preferencesGate.resolve(),
    get client() { return clients[clients.length - 1]; },
    callsOf: (op) => calls.filter((c) => c.op === op).map((c) => c.args),
    async navigate(hash) {
      const changed = new Promise((res) => window.addEventListener("hashchange", res, { once: true }));
      window.location.hash = hash;
      await changed;
      await drain();
    },
    async click(node) {
      node.click();
      await drain();
    },
    async pick(value) {
      const select = hooks.ui.exerciseSelect;
      select.value = value;
      select.dispatchEvent(new window.Event("change", { bubbles: true }));
      await drain();
    },
    async startTake() {
      await ctx.click(hooks.ui.transportBtn);
      ctx.client.cb.onStarted({});
      await drain();
      return ctx.client;
    },
    async sing(f0s, extra = {}) {
      ctx.client.starts.at(-1).take.append(new ArrayBuffer(96000));
      for (const f0 of f0s) {
        ctx.client.cb.onPacket(voiced(f0, extra));
      }
      await drain();
    },
    // A voiced take stopped at `seconds` and finalized into held job `jobId`.
    async takeToRecap({ jobId = "job-1", seconds = 30, f0s = [200, 200, 200, 200, 200] } = {}) {
      await ctx.startTake();
      await ctx.sing(f0s);
      clock.now += seconds * 1000;
      await ctx.click(hooks.ui.transportBtn);
      ctx.client.cb.onStopped(jobId);
      await drain();
    },
  };
  await ctx.navigate("practice");
  return ctx;
}

function mergePrefs(base, patch) {
  const out = JSON.parse(JSON.stringify(base));
  for (const [key, value] of Object.entries(patch)) {
    if (value && typeof value === "object" && !Array.isArray(value) && out[key] && typeof out[key] === "object") {
      out[key] = mergePrefs(out[key], value);
    } else {
      out[key] = value;
    }
  }
  return out;
}

function voiced(f0, extra = {}) {
  return {
    frame: { voiced: true, f0_hz: f0, duration_s: 1.0, rms_dbfs: -18, ...(extra.frame || {}) },
    ...(extra.resonance ? { resonance: extra.resonance } : {}),
    ...(extra.input ? { input: extra.input } : {}),
    ...(extra.exercise ? { exercise: extra.exercise } : {}),
  };
}

// One realtime ExerciseFrameScore for a pitch exercise.
function exerciseScore(exerciseId, timestampS, withinTarget) {
  return {
    schema_version: "exercise-score-v1", exercise_id: exerciseId, timestamp_s: timestampS,
    metric: "pitch_hz", target_value: 190, observed_value: withinTarget ? 191 : 240,
    error: withinTarget ? 1 : 50, within_target: withinTarget, score: withinTarget ? 0.95 : 0.1,
    reasons: ["live_preview"],
  };
}

function silent() {
  return { frame: { voiced: false, f0_hz: null, duration_s: 1.0, rms_dbfs: -60 } };
}

// Visible unless the node or an ancestor is display:none or carries the
// router's `hidden` class.
function shown(node) {
  if (!node || !node.isConnected) return false;
  for (let current = node; current; current = current.parentElement) {
    if (current.style.display === "none" || current.classList.contains("hidden")) return false;
  }
  return true;
}

function text(node) {
  return node ? node.textContent : null;
}

// What the transport and recap show right now.
function snapshot(ctx) {
  const { ui } = ctx;
  return {
    status: text(ui.status),
    // Start and Stop are one button: each counts as disabled unless the
    // button currently reads it and is enabled.
    startDisabled: !(text(ui.transportBtn) === "Start" && !ui.transportBtn.disabled),
    stopDisabled: !(text(ui.transportBtn) === "Stop" && !ui.transportBtn.disabled),
    selectDisabled: ui.exerciseSelect.disabled,
    liveDotIdle: ui.liveDot.classList.contains("idle"),
    recapShown: shown(ui.recapPanel),
    gaugesShown: shown(ui.gaugePanel),
    headline: text(ui.summaryHeadline),
    recapDelta: text(ui.recapDelta),
    saveShown: shown(ui.saveBtn),
    tryAgainShown: shown(ui.tryAgainBtn),
    primaryAction: [ui.discardBtn, ui.saveBtn, ui.tryAgainBtn]
      .filter((btn) => shown(btn) && btn.classList.contains("btn-amber")).map(text),
    takeQualityNote: shown(ui.takeQualityNote) ? text(ui.takeQualityNote) : null,
    saveDisabled: ui.saveBtn.disabled,
    discardDisabled: ui.discardBtn.disabled,
    saveError: shown(ui.saveError) ? text(ui.saveError) : null,
    savedNote: shown(ui.savedNote) ? text(ui.savedNoteText) : null,
    cells: [text(ui.timeInTargetText), text(ui.inTargetPctText)],
    cellLabels: [text(ui.timeInTargetLabel), text(ui.inTargetLabel)],
    targetText: text(ui.targetText),
    resTargetText: text(ui.resTargetText),
  };
}

function gauges(ctx) {
  return ctx.state.gauges.map((g) => ({
    title: g.def.title,
    numeral: text(g.hz),
    unit: text(g.unitLabel),
    lo: text(g.loLabel),
    hi: text(g.hiLabel),
    edgesHidden: g.loLabel.getAttribute("visibility") === "hidden",
    targetArc: g.band.getAttribute("d"),
    pill: text(g.pill),
    spoken: text(g.live),
  }));
}

function lastRecord(ctx) {
  const records = ctx.callsOf("createPracticeRecord");
  return records.length ? records[records.length - 1][0] : null;
}

function guidedBodies() {
  return { exercises: JSON.parse(JSON.stringify(GUIDED_EXERCISES)) };
}

// A fake server whose exercise list follows the saved goal: each goal's
// library carries its own Resonance Target cue and plan rationale.
function goalServer() {
  const library = (resonanceCue, rationale) => {
    const body = guidedBodies().exercises;
    body.items.find((item) => item.id === "resonance-target").cue = resonanceCue;
    body.session_plan.rationale = rationale;
    return body;
  };
  const libraries = {
    feminine_reference: library("Keep it bright.", "today leans brighter."),
    masculine_reference: library("Let it go warm and dark.", "today leans darker."),
  };
  let goal = "feminine_reference";
  let requests = 0;
  const config = () => ({ ...defaultBootBodies().config, goal_profile: goal, goal_profile_chosen: true });
  return {
    requests: () => requests,
    ops: {
      getConfig: () => Promise.resolve(config()),
      getProfiles: () => Promise.resolve({
        profiles: [["feminine_reference", "Feminine reference"], ["masculine_reference", "Masculine reference"]]
          .map(([key, display_name]) => ({ key, display_name, target_bands: {}, target_directions: {} })),
        default_profile: "feminine_reference",
      }),
      updateConfig: (update) => {
        goal = update.goal_profile || goal;
        return Promise.resolve(config());
      },
      getExercises: () => {
        requests += 1;
        return Promise.resolve(JSON.parse(JSON.stringify(libraries[goal])));
      },
    },
  };
}

// The Resonance Target cue and the guided plan's rationale Practice shows.
async function goalView(ctx) {
  await ctx.pick("resonance-target");
  const cue = text(ctx.ui.cueText);
  await ctx.click(ctx.ui.sessionEntryBtn);
  return { cue, plan: text(ctx.ui.sessionContext) };
}

// Open Settings, pick `profile` as the base profile and save.
async function saveGoalInSettings(ctx, profile) {
  await ctx.navigate("settings");
  const doc = ctx.window.document;
  const select = doc.querySelector('select[aria-label="Base profile"]');
  select.value = profile;
  select.dispatchEvent(new ctx.window.Event("change", { bubbles: true }));
  await drain();
  const save = [...doc.querySelectorAll("button")].find((b) => b.textContent === "Save changes");
  await ctx.click(save);
}

// The installed app with the optional synthesizer.
function synthesisCapabilities() {
  return Promise.resolve({
    environment: "http", analysis: true, live: true, cancel: false,
    optional: { synthesis: { klattwerk: true } },
  });
}

function sketchResult(url, released) {
  return { params: {}, audio: { url, release() { released.push(url); } } };
}

// jsdom never plays media; mark the element as playing so a pause shows.
function playing(audio) {
  Object.defineProperty(audio, "paused", { configurable: true, writable: true, value: false });
  audio.pause = function () { this.paused = true; };
}

// What the "Hear the target" block shows.
function sketchView(ctx) {
  const block = ctx.ui.sketchBlock;
  return {
    shown: shown(block),
    heading: text(block.querySelector(".set-label")),
    vowels: [...block.querySelectorAll("button")].map((b) => ({
      label: text(b), pressed: b.getAttribute("aria-pressed"), disabled: b.disabled,
    })),
    players: block.querySelectorAll("audio").length,
    playerShown: shown(ctx.ui.sketchAudio),
    src: ctx.ui.sketchAudio.getAttribute("src"),
    note: text(ctx.ui.sketchNote),
  };
}

function errorLogs(ctx) {
  return ctx.logs.filter(([level]) => level === "error").map(([, message]) => message);
}

function warnLogs(ctx) {
  return ctx.logs.filter(([level]) => level === "warn").map(([, message]) => message);
}

const CASES = {
  async start_request_for_picked_exercise() {
    const ctx = await boot({ bodies: guidedBodies() });
    await ctx.pick("phrase-read");
    await ctx.click(ctx.ui.transportBtn);
    const options = ctx.client.starts[0];
    return { exercise: options.config.exercise, metrics: options.config.enabled_metrics, finalize: options.finalize };
  },

  async start_request_for_free_practice() {
    const ctx = await boot({ bodies: guidedBodies() });
    await ctx.click(ctx.ui.transportBtn);
    const options = ctx.client.starts[0];
    return {
      hasExercise: "exercise" in options.config,
      metrics: options.config.enabled_metrics,
      finalize: options.finalize,
    };
  },

  // A device reports the runtime download it would need; Start asks before
  // a take can begin, and asks no more once the user agreed.
  async runtime_download_disclosure() {
    const ctx = await boot();
    const doc = ctx.window.document;
    const sizes = [];
    ctx.M.installDevice({ runtimeDownloadSize: async () => { sizes.push(1); return 22_400_000; } });
    const notice = () => doc.querySelector('[aria-label="Analysis runtime download"]');
    const button = (label) => [...notice().querySelectorAll("button")].find((b) => b.textContent === label);
    await ctx.click(ctx.ui.transportBtn);
    const asked = {
      text: notice().textContent,
      focused: doc.activeElement.textContent,
      clients: ctx.clients.length,
    };
    await ctx.click(button("Not now"));
    const declined = { notice: notice() !== null, clients: ctx.clients.length, startDisabled: ctx.ui.transportBtn.disabled };
    await ctx.click(ctx.ui.transportBtn);
    await ctx.click(button("Download and start"));
    const agreed = { notice: notice() !== null, clients: ctx.clients.length, startDisabled: ctx.ui.transportBtn.disabled };
    ctx.client.cb.onStopped(null);
    await drain();
    // The download is still running (the size is unchanged), but the user already agreed.
    await ctx.click(ctx.ui.transportBtn);
    return { asked, declined, agreed, again: { notice: notice() !== null, clients: ctx.clients.length }, checks: sizes.length };
  },

  // A question left open in Practice does not hide Home's: an upload there
  // shows its own notice, and agreeing there answers both.
  async runtime_download_asked_on_two_pages() {
    const ctx = await boot({ ops: { startAnalysis: () => Promise.resolve({ job_id: "job-upload" }) } });
    const doc = ctx.window.document;
    ctx.M.installDevice({ runtimeDownloadSize: async () => 22_400_000 });
    const notices = () => [...doc.querySelectorAll('[aria-label="Analysis runtime download"]')];
    await ctx.click(ctx.ui.transportBtn);
    await ctx.click(ctx.ui.transportBtn); // a second Start while Practice asks
    const practiceNotices = notices().length;
    await ctx.navigate("home");
    const input = doc.querySelector('#home-view [data-block="hero"] input[type="file"]');
    const file = new ctx.window.File(["RIFF"], "take.wav", { type: "audio/wav" });
    Object.defineProperty(input, "files", { value: [file] });
    input.dispatchEvent(new ctx.window.Event("change"));
    await drain();
    const homeNotice = notices().find((n) => doc.getElementById("home-view").contains(n));
    const beforeAgree = { notices: notices().length, homeShown: shown(homeNotice), uploads: ctx.callsOf("startAnalysis").length };
    await ctx.click([...homeNotice.querySelectorAll("button")].find((b) => b.textContent === "Download and analyze"));
    return {
      practiceNotices, beforeAgree,
      after: { notices: notices().length, uploads: ctx.callsOf("startAnalysis").length, clients: ctx.clients.length },
    };
  },

  // An installed runtime needs no download, so Start begins the take at once.
  async installed_runtime_starts_without_asking() {
    const ctx = await boot();
    ctx.M.installDevice({ runtimeDownloadSize: async () => 0 });
    await ctx.click(ctx.ui.transportBtn);
    return {
      notice: ctx.window.document.querySelector('[aria-label="Analysis runtime download"]') !== null,
      clients: ctx.clients.length,
    };
  },

  async startup_window() {
    const ctx = await boot({ bodies: guidedBodies() });
    const idle = snapshot(ctx);
    await ctx.click(ctx.ui.transportBtn);
    const starting = snapshot(ctx);
    ctx.ui.transportBtn.disabled = false; // a second click that reaches start()
    await ctx.click(ctx.ui.transportBtn);
    ctx.client.cb.onStatus("Requesting microphone permission…");
    await drain();
    const preAckStatus = text(ctx.ui.status);
    await ctx.pick("phrase-read");
    const refusedPick = { value: ctx.ui.exerciseSelect.value, title: text(ctx.ui.exerciseTitle) };
    ctx.client.cb.onStarted({});
    await drain();
    const running = snapshot(ctx);
    const entryDisabledWhileRunning = ctx.ui.sessionEntryBtn.disabled;
    ctx.client.cb.onStatus("Live preview running.");
    await drain();
    return {
      idle, starting, running, entryDisabledWhileRunning, clients: ctx.clients.length, preAckStatus, refusedPick,
      statusAfterClientHint: text(ctx.ui.status),
    };
  },

  async double_tap_on_start() {
    const ctx = await boot();
    await ctx.click(ctx.ui.transportBtn);
    ctx.client.cb.onStarted({});
    await drain();
    // The second click of a double click, after a fast started ack.
    ctx.ui.transportBtn.dispatchEvent(new ctx.window.MouseEvent("click", { bubbles: true, detail: 2 }));
    await drain();
    const afterSecondTap = { ...snapshot(ctx), stops: ctx.client.stops };
    await ctx.click(ctx.ui.transportBtn);
    return { afterSecondTap, laterStops: ctx.client.stops };
  },

  async stop_and_recap() {
    const ctx = await boot();
    await ctx.startTake();
    await ctx.sing([200, 200, 200, 200, 200]);
    ctx.clock.now += 30_000;
    await ctx.click(ctx.ui.transportBtn);
    const finishing = snapshot(ctx);
    ctx.clock.now += 10_000; // the stop round trip
    ctx.ui.transportBtn.disabled = false; // a second click that reaches stop()
    await ctx.click(ctx.ui.transportBtn);
    ctx.client.cb.onStopped("job-1");
    await drain();
    const { ui } = ctx;
    const readOrder = [ui.recapPlayer, ui.ratingBlock, ui.numbersBlock, ui.summaryActions]
      .map((node) => ({ node, name: node === ui.recapPlayer ? "listen" : node === ui.ratingBlock
        ? "rate" : node === ui.numbersBlock ? "numbers" : "actions" }))
      .sort((a, b) => (a.node.compareDocumentPosition(b.node) & 4 ? -1 : 1))
      .map((entry) => entry.name);
    return {
      finishing, recap: snapshot(ctx), stops: ctx.client.stops,
      audioCalls: ctx.callsOf("jobAudio"),
      audioSrc: ui.recapAudio.getAttribute("src"),
      numbersBlurred: ui.numbersBlock.classList.contains("blurred"),
      readOrder,
      ratingScale: Array.from(ui.ratingDots[0].parentElement.children).map(text),
    };
  },

  async save_linked() {
    const submit = deferred();
    const ctx = await boot({ ops: { submitHeldJob: () => submit.promise } });
    await ctx.takeToRecap({ jobId: "job-1" });
    await ctx.click(ctx.ui.ratingDots[3]);
    const rated = { numbersBlurred: ctx.ui.numbersBlock.classList.contains("blurred") };
    await ctx.click(ctx.ui.saveBtn);
    const inFlight = snapshot(ctx);
    await ctx.click(ctx.ui.discardBtn);
    submit.resolve({ job_id: "job-1" });
    await drain();
    const saved = snapshot(ctx);
    const link = ctx.ui.savedNote.querySelector("a");
    const watcher = ctx.watchers[0];
    watcher.onEvent({ type: "done" });
    await drain();
    return {
      rated, inFlight, saved,
      link: link ? { text: text(link), href: link.getAttribute("href") } : null,
      submitted: ctx.callsOf("submitHeldJob"),
      deletes: ctx.callsOf("deleteSession"),
      record: lastRecord(ctx),
      watched: ctx.watchers.map((w) => w.jobId),
      noteAfterDone: text(ctx.ui.savedNoteText),
      refreshes: ctx.refreshes,
    };
  },

  // The saved note after a linked Save as the job events arrive, and the
  // status of a Start pressed while that analysis runs, in each build.
  async save_follows_analysis() {
    const progress = (phase) => ({ type: "progress", progress: { phase, fraction: 0, message: phase, filename: null } });
    const results = {};
    for (const environment of ["browser", "http"]) {
      const ctx = await boot({ environment });
      await ctx.takeToRecap({ jobId: "job-1" });
      await ctx.click(ctx.ui.saveBtn);
      const notes = [text(ctx.ui.savedNoteText)];
      const watcher = ctx.watchers[0];
      for (const phase of ["queued", "loading", "analyzing"]) {
        watcher.onEvent(progress(phase));
        await drain();
        notes.push(text(ctx.ui.savedNoteText));
      }
      await ctx.click(ctx.ui.transportBtn);
      const waiting = text(ctx.ui.status);
      ctx.client.cb.onStatus("Requesting microphone...");
      await drain();
      const clientHint = text(ctx.ui.status);
      watcher.onEvent({ type: "done" });
      watcher.onEvent(progress("analyzing")); // a stale read delivered late
      await drain();
      ctx.client.cb.onStarted({});
      await drain();
      const started = text(ctx.ui.status);
      await ctx.click(ctx.ui.transportBtn);
      ctx.client.cb.onStopped("job-2");
      await drain();
      await ctx.click(ctx.ui.discardBtn);
      await ctx.click(ctx.ui.transportBtn);
      results[environment] = {
        notes, noteAfterDone: text(ctx.ui.savedNoteText), waiting, clientHint, started,
        afterDoneStart: text(ctx.ui.status),
      };
      closeWindow(ctx.window);
    }
    const failing = await boot({ environment: "browser" });
    await failing.takeToRecap({ jobId: "job-1" });
    await failing.click(failing.ui.saveBtn);
    failing.watchers[0].onEvent({ type: "error", error: { code: "ENGINE_ERROR", message: "Acoustic worker crashed." } });
    await drain();
    await failing.click(failing.ui.transportBtn);
    results.failed = { note: text(failing.ui.savedNoteText), startStatus: text(failing.ui.status) };
    return results;
  },

  async save_submit_outcomes() {
    const outcomes = {
      not_found: new Error("gone"),
      conflict_analyzing: { status: 409, details: { status: "analyzing" } },
      conflict_error: { status: 409, details: { status: "error" } },
      server_error: { status: 500, details: null },
    };
    const results = {};
    for (const [name, spec] of Object.entries(outcomes)) {
      const ctx = await boot({
        ops: {
          submitHeldJob: id => {
            if (id === "recovered-job") return Promise.resolve({ job_id: id });
            const AE = ctx.M.ApplicationError;
            if (name === "not_found") return Promise.reject(new AE("NOT_FOUND", "gone", 404));
            return Promise.reject(new AE("HTTP", "refused", spec.status, spec.details));
          },
        },
      });
      await ctx.takeToRecap({ jobId: "job-9" });
      await ctx.click(ctx.ui.saveBtn);
      const record = lastRecord(ctx);
      results[name] = {
        recordSessionId: record ? record.session_id : "no record",
        after: snapshot(ctx),
        watched: ctx.watchers.map((w) => w.jobId),
        errors: errorLogs(ctx),
      };
      closeWindow(ctx.window);
    }
    return results;
  },

  async save_retry_and_refusal() {
    let attempt = 0;
    const ctx = await boot({
      ops: {
        createPracticeRecord: (body) => {
          attempt += 1;
          if (attempt === 1) return Promise.reject(new ctx.M.ApplicationError("NETWORK_ERROR", "Failed to fetch"));
          if (attempt === 2) {
            return Promise.reject(new ctx.M.ApplicationError("HTTP", "bad", 422));
          }
          return Promise.resolve({ ...body, id: body.record_id });
        },
      },
    });
    await ctx.takeToRecap({ jobId: "job-1" });
    await ctx.click(ctx.ui.saveBtn);
    const networkFailure = snapshot(ctx);
    await ctx.click(ctx.ui.saveBtn);
    const refused = snapshot(ctx);
    await ctx.click(ctx.ui.saveBtn);
    const saved = snapshot(ctx);
    const firstTakeIds = ctx.callsOf("createPracticeRecord").map((args) => args[0].record_id);
    await ctx.takeToRecap({ jobId: "job-2" });
    const secondRecap = snapshot(ctx);
    await ctx.click(ctx.ui.saveBtn);
    return {
      networkFailure, refused, saved, firstTakeIds, secondRecap,
      secondTakeId: lastRecord(ctx).record_id,
      errors: errorLogs(ctx),
    };
  },

  async save_after_another_tab_upgraded_the_store() {
    const ctx = await boot({
      ops: {
        createPracticeRecord: () => Promise.reject(new ctx.M.ApplicationError(
          "STORAGE_UPGRADED", "Vocal Analyzer was updated in another tab. Reload this page to continue.",
        )),
      },
    });
    await ctx.takeToRecap({ jobId: "job-1" });
    await ctx.click(ctx.ui.saveBtn);
    return snapshot(ctx);
  },

  // The browser build with the real browser application and store behind
  // Save's submit: the first Save starts the analysis and its record write
  // fails, so the second Save's submit finds the take already submitted.
  async save_retry_after_the_analysis_started() {
    let heldJobId = null;
    let submitHeldJob = null;
    let getJob = null;
    let hasAnalysis = null;
    let writes = 0;
    const ctx = await boot({
      environment: "browser",
      application: async (M, window) => {
        const files = new Map();
        const store = await M.openBrowserStore({
          indexedDB: new IDBFactory(), channel: null, locks: null,
          blobs: {
            async put(id, blob) { files.set(id, blob); }, async get(id) { return files.get(id); },
            async remove(id) { files.delete(id); }, async keys() { return [...files.keys()]; },
          },
        });
        // The store accepts only plain objects of the page's realm, and the
        // harness's structuredClone (Node's) returns objects of Node's realm.
        const nodeClone = window.structuredClone;
        window.structuredClone = (value) => window.JSON.parse(JSON.stringify(value));
        await store.putSetting("app-config", window.JSON.parse('{"goal_profile_chosen": true}'));
        const app = M.createBrowserApplication({
          store,
          identity: { id: "praat", version: "1" },
          runtime: {
            analyze: async () => window.JSON.parse(JSON.stringify(SAVED_REPORT)),
            presentReport: async (report) => report, cancel() {}, dispose() {},
          },
          exercises: async () => GUIDED_EXERCISES,
        });
        ({ job_id: heldJobId } = await app.finalizeRecording(new window.File(["take"], "take.wav", { type: "audio/wav" }), {}, "hold"));
        window.structuredClone = nodeClone;
        submitHeldJob = app.submitHeldJob;
        getJob = app.getJob;
        hasAnalysis = app.hasAnalysis;
        return app;
      },
      ops: {
        submitHeldJob: (id) => submitHeldJob(id),
        hasAnalysis: (id) => hasAnalysis(id),
        createPracticeRecord: (body) => {
          writes += 1;
          if (writes === 1) {
            return Promise.reject(new ctx.M.ApplicationError(
              "STORAGE_QUOTA",
              "Storage is full. Export recordings, then delete recordings or downloaded models to free space.",
            ));
          }
          return Promise.resolve({ ...body, id: body.record_id });
        },
      },
    });
    // The store's IndexedDB requests settle over more turns than one drain.
    const settled = async () => {
      for (let i = 0; i < 40 && shown(ctx.ui.recapPanel) && ctx.ui.saveBtn.disabled; i += 1) await drain();
    };
    await ctx.takeToRecap({ jobId: heldJobId });
    await ctx.click(ctx.ui.saveBtn);
    await settled();
    const failed = snapshot(ctx);
    await ctx.click(ctx.ui.saveBtn);
    await settled();
    return {
      failed,
      saved: snapshot(ctx),
      heldJobId,
      submitted: ctx.callsOf("submitHeldJob").length,
      recordSessionIds: ctx.callsOf("createPracticeRecord").map((args) => args[0].session_id),
      watched: ctx.watchers.map((w) => w.jobId),
      deletes: ctx.callsOf("deleteSession"),
      jobStatus: (await getJob(heldJobId)).status,
    };
  },

  async save_records_the_take_as_practiced() {
    const ctx = await boot({ bodies: guidedBodies() });
    await ctx.pick("phrase-read");
    await ctx.startTake();
    // The first voiced packet is the onset the voicing gate refuses; the
    // other four score 3 of 4 frames on the contour.
    [true, true, false, true, true].forEach((within, i) => {
      ctx.client.cb.onPacket(voiced(191, { exercise: exerciseScore("phrase-read", i, within) }));
    });
    await drain();
    ctx.clock.now += 30_000;
    await ctx.click(ctx.ui.transportBtn);
    ctx.client.cb.onStopped("job-1");
    await drain();
    await ctx.pick("sovte-warmup"); // changed between Stop and Save
    await ctx.click(ctx.ui.saveBtn);
    return { record: lastRecord(ctx) };
  },

  async resonance_exercise_scores_against_its_dispersion_range() {
    const ctx = await boot({ bodies: guidedBodies() });
    await ctx.pick("resonance-target"); // targets 1100 Hz dispersion, tolerance 90
    await ctx.startTake();
    [1100, 1110, 1090, 1400, 1105].forEach((hz, i) => {
      const score = {
        ...exerciseScore("resonance-target", i, hz < 1200),
        metric: "formant_dispersion_hz", target_value: 1100, observed_value: hz,
      };
      ctx.client.cb.onPacket(voiced(200, { resonance: { formant_dispersion_hz: hz }, exercise: score }));
    });
    await drain();
    ctx.clock.now += 10_000;
    await ctx.click(ctx.ui.transportBtn);
    ctx.client.cb.onStopped("job-1");
    await drain();
    return {
      headline: text(ctx.ui.summaryHeadline),
      stats: Array.from(ctx.ui.summaryStats.children).map((c) => c.textContent),
    };
  },

  async poor_take_recaps() {
    const ctx = await boot();
    // 5 s of voice in a 30 s take.
    await ctx.takeToRecap({ jobId: "job-1", seconds: 30 });
    const silent = snapshot(ctx);
    await ctx.click(ctx.ui.discardBtn);
    await ctx.startTake();
    await ctx.sing([200, 200, 200, 200, 200], { input: { clipping_fraction: 0.06 } });
    ctx.clock.now += 5_000;
    await ctx.click(ctx.ui.transportBtn);
    ctx.client.cb.onStopped("job-2");
    await drain();
    const clipped = snapshot(ctx);
    await ctx.click(ctx.ui.discardBtn);
    await ctx.takeToRecap({ jobId: "job-3", seconds: 5 });
    const fine = snapshot(ctx);
    await ctx.click(ctx.ui.discardBtn);
    await ctx.startTake();
    ctx.clock.now += 3_000;
    await ctx.click(ctx.ui.transportBtn);
    ctx.client.cb.onStopped("job-4");
    await drain();
    const empty = snapshot(ctx);
    return { silent, clipped, fine, empty };
  },

  async discard_deletes_the_held_take() {
    const ctx = await boot();
    await ctx.takeToRecap({ jobId: "job-1" });
    await ctx.click(ctx.ui.discardBtn);
    const after = snapshot(ctx);
    return { after, deletes: ctx.callsOf("deleteSession"), records: ctx.callsOf("createPracticeRecord") };
  },

  // Take recovery in another tab skips a held take whose recap holds its lock.
  async recap_holds_a_lock_on_its_held_take() {
    const ctx = await boot();
    const held = new Set();
    Object.defineProperty(ctx.window.navigator, "locks", { configurable: true, value: {
      async request(name, _options, callback) {
        held.add(name);
        try { return await callback({ name }); } finally { held.delete(name); }
      },
    } });
    await ctx.takeToRecap({ jobId: "job-1" });
    const firstRecap = [...held];
    await ctx.click(ctx.ui.discardBtn);
    await ctx.takeToRecap({ jobId: "job-2" });
    return { firstRecap, secondRecap: [...held] };
  },

  async discard_delete_failure() {
    const ctx = await boot({ ops: { deleteSession: () => Promise.reject(new Error("503")) } });
    await ctx.takeToRecap({ jobId: "job-1" });
    await ctx.click(ctx.ui.discardBtn);
    return { after: snapshot(ctx), errors: errorLogs(ctx) };
  },

  async connection_drop_after_voice_keeps_the_take() {
    const ctx = await boot();
    await ctx.startTake();
    await ctx.sing([200, 200, 200, 200]);
    ctx.clock.now += 20_000;
    ctx.client.cb.onError("Connection lost.");
    await drain();
    const recap = snapshot(ctx);
    await ctx.click(ctx.ui.saveBtn);
    return { recap, submitted: ctx.callsOf("submitHeldJob"), record: lastRecord(ctx) };
  },

  async interrupted_take_is_kept_with_its_notice() {
    const ctx = await boot();
    await ctx.startTake();
    await ctx.sing([200, 200, 200, 200]);
    ctx.clock.now += 20_000;
    ctx.client.cb.onStopped("job-7", "Recording reached the 10-minute limit.");
    await drain();
    const recap = snapshot(ctx);
    await ctx.click(ctx.ui.saveBtn);
    return { recap, submitted: ctx.callsOf("submitHeldJob"), record: lastRecord(ctx) };
  },

  // A take whose audio could not be saved arrives with onError's `recording`,
  // after voice (the recap opens) and before any voice (the transport resets).
  async unsaved_take_is_offered_for_download() {
    const results = {};
    for (const [name, voiceFirst] of [["afterVoice", true], ["beforeVoice", false]]) {
      const ctx = await boot();
      const downloads = [];
      ctx.window.URL.createObjectURL = (blob) => { downloads.push({ size: blob.size, type: blob.type }); return "blob:take"; };
      ctx.window.URL.revokeObjectURL = () => {};
      ctx.window.HTMLAnchorElement.prototype.click = function () {
        downloads.at(-1).href = this.getAttribute("href");
        downloads.at(-1).filename = this.download;
      };
      await ctx.startTake();
      if (voiceFirst) await ctx.sing([200, 200, 200, 200]);
      const recording = new ctx.window.File([new Uint8Array(44 + 32000 * 2)], "realtime-session.wav", { type: "audio/wav" });
      ctx.client.cb.onError("The recording could not be saved. Browser storage is full. Download the take to keep it.", recording);
      await drain();
      const button = [...ctx.ui.status.querySelectorAll("button")];
      const after = snapshot(ctx);
      if (button.length) await ctx.click(button[0]);
      results[name] = { after, buttons: button.map((node) => text(node)), downloads, submitted: ctx.callsOf("submitHeldJob") };
    }
    return results;
  },

  async error_before_voice_resets() {
    const ctx = await boot();
    await ctx.startTake();
    ctx.client.cb.onError("Microphone disconnected.");
    await drain();
    return { after: snapshot(ctx) };
  },

  async leave_mid_take_stops_and_keeps_the_recap() {
    const ctx = await boot();
    await ctx.startTake();
    await ctx.sing([200, 200, 200, 200]);
    ctx.clock.now += 12_000;
    await ctx.navigate("home");
    const stops = ctx.client.stops;
    ctx.client.cb.onStopped("job-4");
    await drain();
    await ctx.navigate("practice");
    return { stops, after: snapshot(ctx) };
  },

  async leave_during_startup_cancels() {
    const results = {};
    const terminals = {
      stopped: (client) => client.cb.onStopped("job-5"),
      discarded: (client) => client.cb.onDiscarded(),
      error: (client) => client.cb.onError("Recording too short."),
    };
    for (const [name, deliver] of Object.entries(terminals)) {
      const ctx = await boot();
      await ctx.click(ctx.ui.transportBtn);
      await ctx.navigate("home");
      const stops = ctx.client.stops;
      ctx.client.cb.onStarted({}); // a started ack racing the stop
      await drain();
      const afterAck = snapshot(ctx);
      deliver(ctx.client);
      await drain();
      await ctx.navigate("practice");
      results[name] = { stops, afterAck, after: snapshot(ctx), deletes: ctx.callsOf("deleteSession") };
      closeWindow(ctx.window);
    }
    return results;
  },

  async stale_client_cannot_reset_a_newer_take() {
    const ctx = await boot();
    // The first startup is abandoned while its microphone prompt is open: its
    // start promise stays pending until after a newer take is running.
    const firstStart = deferred();
    ctx.startResults.push(firstStart.promise);
    await ctx.click(ctx.ui.transportBtn);
    const first = ctx.client;
    await ctx.navigate("home");
    first.cb.onStopped(null);
    await drain();
    await ctx.navigate("practice");
    const second = await ctx.startTake();
    // The abandoned startup's late terminals land after the newer take began.
    firstStart.reject(new Error("Permission denied."));
    first.cb.onError("Permission denied.");
    first.cb.onStopped("job-stale");
    first.cb.onDiscarded();
    first.cb.onStatus("Stale status.");
    await drain();
    const afterStale = snapshot(ctx);
    await ctx.click(ctx.ui.transportBtn);
    return {
      afterStale, secondStops: second.stops, clients: ctx.clients.length,
      deletes: ctx.callsOf("deleteSession"),
    };
  },

  // The browser build on a device without the analysis runtime: every runtime
  // operation fails the way an absent runtime does, and is counted.
  async targets_paint_without_the_runtime() {
    const runtimeCalls = [];
    const files = new Map();
    const ctx = await boot({
      application: async (M) => {
        const absent = (name) => async () => {
          runtimeCalls.push(name);
          throw new M.ApplicationError("RUNTIME_NOT_DOWNLOADED", "The analysis runtime is not downloaded.");
        };
        return M.createBrowserApplication({
          store: await M.openBrowserStore({
            indexedDB: new IDBFactory(), channel: null, locks: null,
            blobs: {
              async put(id, blob) { files.set(id, blob); }, async get(id) { return files.get(id); },
              async remove(id) { files.delete(id); }, async keys() { return [...files.keys()]; },
            },
          }),
          identity: { id: "absent-runtime", version: "1" },
          runtime: { analyze: absent("analyze"), presentReport: absent("presentReport"), cancel() {}, dispose() {} },
          exercises: absent("exercises"),
        });
      },
    });
    await drain();
    const asked = shown(ctx.ui.goalChoice);
    const goal = (await ctx.M.application.getConfig()).goal_profile;
    await ctx.click(ctx.ui.goalChoiceButtons.querySelector(`[data-profile="${goal}"]`));
    await drain();
    const practice = { asked, chosen: !shown(ctx.ui.goalChoice), targetText: text(ctx.ui.targetText),
      resTargetText: text(ctx.ui.resTargetText), exercises: ctx.ui.exerciseSelect.options.length - 1 };
    await ctx.navigate("home");
    await drain();
    return { practice, homeTargets: ctx.M.homeTestHooks.state.targets, runtimeCalls };
  },

  // Saved recordings on a device without the analysis runtime, as a backup
  // import leaves them: opening Practice asks before the exercise list
  // downloads the runtime, Start asks the same question for the take, "Not
  // now" leaves free practice, and agreeing at Start builds the list.
  async saved_recordings_ask_before_practice_downloads_the_runtime() {
    const libraries = [];
    const ctx = await boot({
      application: async (M, window) => {
        const files = new Map();
        const store = await M.openBrowserStore({
          indexedDB: new IDBFactory(), channel: null, locks: null,
          blobs: {
            async put(id, blob) { files.set(id, blob); }, async get(id) { return files.get(id); },
            async remove(id) { files.delete(id); }, async keys() { return [...files.keys()]; },
          },
        });
        // The store accepts only plain objects of the page's realm, and the
        // harness's structuredClone (Node's) returns objects of Node's realm.
        const nodeClone = window.structuredClone;
        window.structuredClone = (value) => window.JSON.parse(JSON.stringify(value));
        const provenance = { settings: {}, config: { goal_profile: "feminine" }, profile: { key: "feminine" }, runtime: { id: "praat", version: "1" }, models: [] };
        await store.createJob({ id: "one", status: "queued" }, new window.Blob(["recording"], { type: "audio/wav" }), provenance);
        const claim = await store.claimJob("one", "tab");
        await store.completeJob("one", claim.generation, "tab", {
          id: "one", filename: "voice.wav", label: null, timestamp: "2026-09-22T00:00:00Z", has_audio: true, result: SAVED_REPORT,
        });
        await store.putSetting("app-config", window.JSON.parse('{"goal_profile_chosen": true}'));
        window.structuredClone = nodeClone;
        M.installDevice({ runtimeDownloadSize: async () => 22_400_000 });
        const unused = async () => { throw new Error("no analysis in this case"); };
        return M.createBrowserApplication({
          store,
          identity: { id: "absent-runtime", version: "1" },
          runtime: { analyze: unused, presentReport: unused, cancel() {}, dispose() {} },
          exercises: async (reports) => { libraries.push(reports.length); return GUIDED_EXERCISES; },
        });
      },
    });
    await drain();
    const doc = ctx.window.document;
    const notice = () => doc.querySelector('[aria-label="Analysis runtime download"]');
    const buttons = () => (notice() ? [...notice().querySelectorAll("button")].map((b) => b.textContent) : []);
    const button = (label) => [...notice().querySelectorAll("button")].find((b) => b.textContent === label);
    const exercises = () => ctx.ui.exerciseSelect.options.length - 1;
    const opened = { notice: notice() !== null, buttons: buttons(), libraries: [...libraries], exercises: exercises() };
    await ctx.click(ctx.ui.transportBtn);
    const startAsked = { notices: doc.querySelectorAll('[aria-label="Analysis runtime download"]').length, buttons: buttons(), clients: ctx.clients.length };
    await ctx.click(button("Not now"));
    const declined = { notice: notice() !== null, libraries: [...libraries], exercises: exercises(), clients: ctx.clients.length };
    await ctx.click(ctx.ui.transportBtn);
    await ctx.click(button("Download and start"));
    await drain();
    return { opened, startAsked, declined, agreed: { libraries, exercises: exercises(), clients: ctx.clients.length } };
  },

  // No goal profile chosen yet: Practice asks for one in place of the
  // cockpit, saves the pick through updateConfig, then shows the targets.
  async first_visit_asks_for_a_goal() {
    const profiles = [
      ["feminine_reference", "Feminine reference"], ["masculine_reference", "Masculine reference"],
      ["androgynous_reference", "Androgynous reference"], ["custom_tracking_only", "Tracking only (no target)"],
    ].map(([key, display_name]) => ({ key, display_name, target_bands: {}, target_directions: {} }));
    const updates = deferred();
    const ctx = await boot({
      bodies: { config: { ...defaultBootBodies().config, goal_profile_chosen: false } },
      ops: {
        getProfiles: () => Promise.resolve({ profiles, default_profile: "feminine_reference" }),
        updateConfig: (update) => updates.promise.then(() => {
          ctx.bodies.config = { ...ctx.bodies.config, ...update, goal_profile_chosen: true };
          return JSON.parse(JSON.stringify(ctx.bodies.config));
        }),
      },
    });
    const view = () => ({
      asked: shown(ctx.ui.goalChoice), mainShown: shown(ctx.ui.main), barShown: shown(ctx.ui.bar),
    });
    const buttons = [...ctx.ui.goalChoiceButtons.querySelectorAll("button")];
    const asking = {
      ...view(),
      heading: text(ctx.ui.goalChoice.querySelector("h1")),
      buttons: buttons.map(text),
    };
    await ctx.click(buttons[1]);
    const saving = { ...view(), disabled: buttons.every((b) => b.disabled) };
    updates.resolve();
    await drain();
    const chosen = { ...view(), targetText: text(ctx.ui.targetText), provenance: text(ctx.ui.pitchProvenance) };
    // The real PUT clears the 5 s /config read cache; this fake does not, so let it expire.
    ctx.clock.now += 6000;
    await ctx.navigate("home");
    await ctx.navigate("practice");
    return { asking, saving, chosen, revisit: view(), updates: ctx.callsOf("updateConfig") };
  },

  async a_failed_goal_save_asks_again() {
    const ctx = await boot({
      bodies: { config: { ...defaultBootBodies().config, goal_profile_chosen: false } },
      ops: {
        getProfiles: () => Promise.resolve({ profiles: [{ key: "feminine_reference", display_name: "Feminine reference", target_bands: {}, target_directions: {} }], default_profile: "feminine_reference" }),
        updateConfig: () => Promise.reject(new Error("HTTP 500")),
      },
    });
    const button = ctx.ui.goalChoiceButtons.querySelector("button");
    await ctx.click(button);
    return {
      asked: shown(ctx.ui.goalChoice), mainShown: shown(ctx.ui.main), error: text(ctx.ui.goalChoiceError),
      disabled: button.disabled, warned: warnLogs(ctx).some((w) => w.includes("Practice goal choice failed to save")),
    };
  },

  async unloadable_goals_say_so() {
    const ctx = await boot({
      bodies: { config: { ...defaultBootBodies().config, goal_profile_chosen: false } },
      ops: { getProfiles: () => Promise.reject(new Error("HTTP 500")) },
    });
    return {
      asked: shown(ctx.ui.goalChoice), mainShown: shown(ctx.ui.main), error: text(ctx.ui.goalChoiceError),
      warned: warnLogs(ctx).some((w) => w.includes("Practice goal profiles failed to load")),
    };
  },

  // The plan and cues follow the goal profile, so a goal chosen in-page
  // refetches the exercise list; the list asked for before the choice,
  // answering late, must not put the old goal's cues back.
  async a_goal_chosen_in_page_brings_its_cues() {
    const library = (resonanceCue, rationale) => {
      const body = guidedBodies().exercises;
      body.items.find((item) => item.id === "resonance-target").cue = resonanceCue;
      body.session_plan.rationale = rationale;
      return body;
    };
    const libraries = {
      feminine_reference: library("Keep it bright.", "today leans brighter."),
      masculine_reference: library("Let it go warm and dark.", "today leans darker."),
    };
    const first = deferred();
    let goal = "feminine_reference";
    let requests = 0;
    const ctx = await boot({
      bodies: { config: { ...defaultBootBodies().config, goal_profile_chosen: false } },
      ops: {
        getProfiles: () => Promise.resolve({
          profiles: [["feminine_reference", "Feminine reference"], ["masculine_reference", "Masculine reference"]]
            .map(([key, display_name]) => ({ key, display_name, target_bands: {}, target_directions: {} })),
          default_profile: "feminine_reference",
        }),
        updateConfig: (update) => {
          goal = update.goal_profile;
          return Promise.resolve({ ...defaultBootBodies().config, goal_profile: goal, goal_profile_chosen: true });
        },
        getExercises: () => {
          requests += 1;
          const body = JSON.parse(JSON.stringify(libraries[goal]));
          return requests === 1 ? first.promise.then(() => body) : Promise.resolve(body);
        },
      },
    });
    const view = async () => {
      await ctx.pick("resonance-target");
      const cue = text(ctx.ui.cueText);
      await ctx.click(ctx.ui.sessionEntryBtn);
      return { cue, plan: text(ctx.ui.sessionContext), options: ctx.ui.exerciseSelect.options.length - 1 };
    };
    await ctx.click(ctx.ui.goalChoiceButtons.querySelector('[data-profile="masculine_reference"]'));
    const chosen = await view();
    first.resolve();
    await drain();
    return { chosen, afterStaleReply: await view(), requests };
  },

  // Settings saves a goal while Practice is hidden; showing Practice again in
  // the same page brings that goal's cues and plan.
  async a_goal_saved_in_settings_brings_its_cues() {
    const server = goalServer();
    const ctx = await boot({ ops: server.ops });
    const before = await goalView(ctx);
    await saveGoalInSettings(ctx, "masculine_reference");
    await ctx.navigate("practice");
    return { before, after: await goalView(ctx), requests: server.requests() };
  },

  // Leaving Practice mid-take stops it, but the stop's round trip can still
  // be finishing when Practice is shown again with a goal saved in Settings:
  // the list stays until the take ends, then switches to the new goal.
  async a_goal_saved_in_settings_waits_for_the_take() {
    const server = goalServer();
    const ctx = await boot({ ops: server.ops });
    await ctx.pick("resonance-target");
    await ctx.startTake();
    await ctx.sing([200, 200, 200, 200]);
    await saveGoalInSettings(ctx, "masculine_reference");
    await ctx.navigate("practice");
    const finishing = {
      cue: text(ctx.ui.cueText),
      exercise: ctx.ui.exerciseSelect.value,
      requests: server.requests(),
    };
    ctx.client.cb.onStopped("job-1");
    await drain();
    return {
      finishing,
      ended: { cue: text(ctx.ui.cueText), requests: server.requests() },
      recapExercise: ctx.state.lastSummary.exerciseTitle,
    };
  },

  async a_chosen_goal_is_not_asked_again() {
    const ctx = await boot();
    return { asked: shown(ctx.ui.goalChoice), mainShown: shown(ctx.ui.main) };
  },

  async loader_holds_until_targets_settle() {
    const targets = deferred();
    const ctx = await boot({ ops: { getTargets: () => targets.promise } });
    const loader = ctx.ui.loader;
    const holding = {
      loaderShown: shown(loader),
      loaderDisplay: loader.style.display,
      loaderRole: loader.getAttribute("role"),
      loaderLabel: loader.getAttribute("aria-label"),
      mainShown: shown(ctx.ui.main),
      barShown: shown(ctx.ui.bar),
      targetText: text(ctx.ui.targetText),
    };
    targets.resolve(defaultBootBodies().sessions);
    await drain();
    const revealed = {
      loaderShown: shown(loader), mainShown: shown(ctx.ui.main), barShown: shown(ctx.ui.bar),
      targetText: text(ctx.ui.targetText),
    };
    // A warm revisit reveals at once even while its refresh is pending.
    ctx.M.application.getTargets = () => new Promise(() => {});
    await ctx.navigate("home");
    await ctx.navigate("practice");
    return {
      holding, revealed,
      revisit: { loaderShown: shown(loader), mainShown: shown(ctx.ui.main) },
    };
  },

  async loader_safety_timer_reveals_a_hung_load() {
    const ctx = await boot({ ops: { getTargets: () => new Promise(() => {}) } });
    const before = shown(ctx.ui.main);
    ctx.safetyTimers.forEach((fire) => fire());
    await drain();
    return { before, after: shown(ctx.ui.main), loaderShown: shown(ctx.ui.loader) };
  },

  async target_refresh_failure_keeps_the_last_band() {
    const ctx = await boot();
    const loaded = snapshot(ctx);
    ctx.M.application.getTargets = () => Promise.reject(new Error("HTTP 500"));
    await ctx.navigate("home");
    await ctx.navigate("practice");
    return { loaded, after: snapshot(ctx), warnings: warnLogs(ctx) };
  },

  async target_first_load_failure() {
    const ctx = await boot({ ops: { getTargets: () => Promise.reject(new Error("HTTP 500")) } });
    const after = snapshot(ctx);
    const gauge = gauges(ctx)[0];
    await ctx.takeToRecap();
    await ctx.click(ctx.ui.saveBtn);
    const record = lastRecord(ctx);
    return {
      after, gauge, recap: { recapDelta: text(ctx.ui.recapDelta) },
      record: { target_low: record.target_low, target_high: record.target_high,
        percent_in_target: record.percent_in_target },
    };
  },

  async tracking_only_profile() {
    const sessions = defaultBootBodies().sessions;
    sessions.targets = { pitch: null, resonance: null };
    const ctx = await boot({ bodies: { sessions } });
    const idle = snapshot(ctx);
    const gauge = gauges(ctx)[0];
    await ctx.takeToRecap();
    const recap = snapshot(ctx);
    await ctx.click(ctx.ui.saveBtn);
    const record = lastRecord(ctx);
    return {
      idle, gauge, recap,
      record: { target_low: record.target_low, target_high: record.target_high,
        percent_in_target: record.percent_in_target, median_pitch_hz: record.median_pitch_hz },
    };
  },

  async take_keeps_its_bands_until_resolved() {
    const ctx = await boot();
    // A revisit's targets refresh is still in flight when the take starts,
    // and resolves with a moved band mid-take.
    const refresh = deferred();
    ctx.M.application.getTargets = () => refresh.promise;
    await ctx.navigate("home");
    await ctx.navigate("practice");
    await ctx.startTake();
    const sessions = defaultBootBodies().sessions;
    sessions.targets.pitch = { low: 300, high: 400 };
    refresh.resolve(sessions);
    await drain();
    const midTake = snapshot(ctx);
    await ctx.sing([200, 200, 200, 200, 200]);
    const afterSinging = snapshot(ctx);
    ctx.clock.now += 5_000;
    await ctx.click(ctx.ui.transportBtn);
    ctx.client.cb.onStopped("job-1");
    await drain();
    const recap = snapshot(ctx);
    await ctx.click(ctx.ui.discardBtn);
    return { midTake, afterSinging, recap, afterDiscard: snapshot(ctx) };
  },

  async failed_startup_thaws_the_bands() {
    const ctx = await boot();
    await ctx.startTake();
    const sessions = defaultBootBodies().sessions;
    sessions.targets.pitch = { low: 300, high: 400 };
    ctx.M.application.getTargets = () => Promise.resolve(sessions);
    await ctx.navigate("home");
    await ctx.navigate("practice");
    const midTake = snapshot(ctx).targetText;
    ctx.client.cb.onError("Microphone disconnected.");
    await drain();
    return { midTake, afterReset: snapshot(ctx).targetText };
  },

  async exercise_list_failure_retries_on_revisit() {
    let attempt = 0;
    const body = guidedBodies().exercises;
    const ctx = await boot({
      ops: {
        getExercises: () => {
          attempt += 1;
          return attempt === 1 ? Promise.reject(new Error("HTTP 502")) : Promise.resolve(body);
        },
      },
    });
    const options = () => Array.from(ctx.ui.exerciseSelect.options).map((o) => o.value);
    const afterFailure = options();
    await ctx.navigate("home");
    await ctx.navigate("practice");
    const afterRetry = options();
    await ctx.navigate("home");
    await ctx.navigate("practice");
    return { afterFailure, afterRetry, attempts: attempt, warnings: warnLogs(ctx) };
  },

  async gauge_picker_persists_the_choice() {
    const ctx = await boot();
    const initial = gauges(ctx).map((g) => g.title);
    const initialLabels = snapshot(ctx).cellLabels;
    await ctx.click(ctx.ui.gaugeButtons.resonance);
    const resonance = {
      gauges: gauges(ctx).map((g) => g.title),
      pressed: ctx.ui.gaugeButtons.resonance.getAttribute("aria-pressed"),
      labels: snapshot(ctx).cellLabels,
    };
    await ctx.click(ctx.ui.gaugeButtons.both);
    return {
      initial, initialLabels, resonance,
      both: gauges(ctx).map((g) => g.title),
      patches: ctx.callsOf("patchPreferences").map((args) => args[0]),
    };
  },

  async gauge_click_before_preferences_load() {
    // Neither the preferences GET nor the PATCH has answered when the
    // click lands. The GET was sent before the click, so it answers with the
    // stored preferences from before the PATCH.
    const patched = deferred();
    const ctx = await boot({
      pendingPreferences: true,
      ops: { patchPreferences: () => patched.promise },
    });
    await ctx.click(ctx.ui.gaugeButtons.resonance);
    const beforeLoad = gauges(ctx).map((g) => g.title);
    const patches = ctx.callsOf("patchPreferences").map((args) => args[0]);
    patched.resolve(JSON.parse(JSON.stringify(mergePrefs(ctx.bodies.preferences, patches[0]))));
    await drain();
    ctx.resolvePreferences();
    await drain();
    return { beforeLoad, patches, afterLoad: gauges(ctx).map((g) => g.title) };
  },

  async feedback_mode_persists_per_field() {
    const ctx = await boot();
    const control = text(ctx.ui.feedbackControl);
    const label = text(ctx.ui.feedbackControl.previousElementSibling);
    await ctx.click(ctx.ui.feedbackButtons.blind);
    return {
      control, label,
      dataFb: ctx.ui.main.getAttribute("data-fb"),
      pressed: ctx.ui.feedbackButtons.blind.getAttribute("aria-pressed"),
      patches: ctx.callsOf("patchPreferences").map((args) => args[0]),
    };
  },

  async manual_carryover_pick_practices_blind() {
    const ctx = await boot({ bodies: guidedBodies() });
    await ctx.pick("carryover-prompt");
    const picked = {
      dataFb: ctx.ui.main.getAttribute("data-fb"),
      blindPressed: ctx.ui.feedbackButtons.blind.getAttribute("aria-pressed"),
    };
    await ctx.takeToRecap();
    await ctx.click(ctx.ui.saveBtn);
    const record = lastRecord(ctx);
    return {
      picked,
      record: { feedback_mode: record.feedback_mode, stage_kind: record.stage_kind,
        plan_id: record.plan_id },
    };
  },

  async resonance_readouts() {
    const bodies = {
      preferences: {
        ...defaultBootBodies().preferences,
        layout: { practice: [{ id: "ring", type: "ring", fields: ["f0", "formant_dispersion"] }] },
      },
    };
    const ctx = await boot({ bodies });
    const idle = gauges(ctx);
    const aside = snapshot(ctx).resTargetText;
    await ctx.startTake();
    await ctx.sing([200, 200, 200, 200, 200, 200, 200],
      { resonance: { formant_dispersion_hz: 1234 } });
    const liveHz = gauges(ctx);
    const liveCells = snapshot(ctx);
    await ctx.M.prefs.patch({ display: { resonance_unit: "vtl_cm" } });
    await drain();
    ctx.clock.now += 5_000; // past the spoken readout's minimum gap
    ctx.client.cb.onPacket(voiced(200, { resonance: { formant_dispersion_hz: 1234 } }));
    await drain();
    const pageText = ctx.window.document.body.textContent;
    return {
      idle, aside, liveHz, liveCells: { cells: liveCells.cells, labels: liveCells.cellLabels }, liveCm: gauges(ctx), asideCm: snapshot(ctx).resTargetText,
      notComparableMentions: pageText.split("not yet comparable").length - 1,
    };
  },

  async gauge_info_tooltips() {
    const bodies = {
      preferences: {
        ...defaultBootBodies().preferences,
        layout: { practice: [{ id: "ring", type: "ring", fields: ["f0", "formant_dispersion"] }] },
      },
    };
    const ctx = await boot({ bodies });
    const { document } = ctx.window;
    return ctx.state.gauges.map((g) => {
      const button = g.root.querySelector("button.gauge-info");
      const tip = button && document.getElementById(button.getAttribute("aria-describedby"));
      return {
        title: g.def.title,
        buttonLabel: button && button.getAttribute("aria-label"),
        tipRole: tip && tip.getAttribute("role"),
        tipText: tip && tip.textContent,
      };
    });
  },

  async provenance_follows_overrides() {
    const ctx = await boot();
    const profile = [text(ctx.ui.pitchProvenance), text(ctx.ui.resProvenance)];
    const editLinks = Array.from(ctx.window.document.querySelectorAll("#practice-view a"))
      .filter((a) => a.textContent === "edit target")
      .map((a) => a.getAttribute("href"));
    await ctx.M.prefs.patch({ target_overrides: { pitch: { low: 170, high: 240 } } });
    await drain();
    return { profile, editLinks, overridden: [text(ctx.ui.pitchProvenance), text(ctx.ui.resProvenance)] };
  },

  async rail_describes_the_selected_exercise() {
    const bodies = guidedBodies();
    bodies.exercises.items[2].summary = "Read the line, lifting into the last word.";
    const ctx = await boot({ bodies });
    const free = { title: text(ctx.ui.exerciseTitle), copy: text(ctx.ui.exerciseCopy),
      cueShown: shown(ctx.ui.cueCard) };
    const contourShown = {};
    for (const id of ["sovte-warmup", "resonance-target", "carryover-prompt", "phrase-read"]) {
      await ctx.pick(id);
      contourShown[id] = shown(ctx.ui.contourStrip);
    }
    return {
      free, contourShown,
      picked: { title: text(ctx.ui.exerciseTitle), copy: text(ctx.ui.exerciseCopy),
        cue: text(ctx.ui.cueText), cueShown: shown(ctx.ui.cueCard) },
    };
  },

  async guided_ladder_navigation() {
    const ctx = await boot({ bodies: guidedBodies() });
    const view = () => ({
      selectShown: shown(ctx.ui.exerciseSelect),
      stepperShown: shown(ctx.ui.stepper),
      label: text(ctx.ui.stepLabel),
      exercise: ctx.state.exercise,
      prevDisabled: ctx.ui.stepPrev.disabled,
      nextDisabled: ctx.ui.stepNext.disabled,
      exitDisabled: ctx.ui.freePracticeLink.disabled,
      entryDisabled: ctx.ui.sessionEntryBtn.disabled,
      entryTitle: text(ctx.ui.sessionEntryTitle),
      context: shown(ctx.ui.sessionContext) ? text(ctx.ui.sessionContext) : null,
    });
    const free = view();
    await ctx.click(ctx.ui.sessionEntryBtn);
    const entered = view();
    await ctx.click(ctx.ui.stepNext);
    const next = view();
    await ctx.click(ctx.ui.stepPrev);
    const prev = view();
    await ctx.click(ctx.ui.freePracticeLink);
    const exited = view();
    await ctx.click(ctx.ui.sessionEntryBtn);
    await ctx.pick("carryover-prompt"); // diverges from the active rung
    const divergentPick = view();
    return { free, entered, next, prev, exited, divergentPick };
  },

  async guided_ladder_take_lifecycle() {
    const ctx = await boot({ bodies: guidedBodies() });
    const label = () => text(ctx.ui.stepLabel);
    await ctx.click(ctx.ui.sessionEntryBtn);
    await ctx.startTake();
    const running = { next: ctx.ui.stepNext.disabled, exit: ctx.ui.freePracticeLink.disabled };
    await ctx.sing([180, 180, 180, 180, 180]);
    ctx.clock.now += 10_000;
    await ctx.click(ctx.ui.transportBtn);
    ctx.client.cb.onStopped("job-1");
    await drain();
    const recapLocked = {
      next: ctx.ui.stepNext.disabled, exit: ctx.ui.freePracticeLink.disabled,
      saveHintShown: shown(ctx.ui.saveHint),
    };
    ctx.ui.stepNext.disabled = false; // a click that reaches the handler anyway
    await ctx.click(ctx.ui.stepNext);
    const labelAfterLockedClick = label();
    await ctx.pick("carryover-prompt"); // a pick while the recap decision pends
    const labelAfterRecapPick = label();
    await ctx.click(ctx.ui.saveBtn);
    const record = lastRecord(ctx);
    const afterSave = label();
    // An empty take (no voiced audio) dismissed with Discard keeps the rung.
    await ctx.startTake();
    ctx.clock.now += 3_000;
    await ctx.click(ctx.ui.transportBtn);
    ctx.client.cb.onStopped("job-2");
    await drain();
    const emptySaveShown = shown(ctx.ui.saveBtn);
    await ctx.click(ctx.ui.discardBtn);
    const afterEmptyDiscard = label();
    // Discarding a real take keeps the rung, so the user can do it again.
    await ctx.takeToRecap({ jobId: "job-3", seconds: 10, f0s: [200, 200, 200, 200, 200] });
    await ctx.click(ctx.ui.discardBtn);
    const afterRealDiscard = label();
    // Try again on a mostly silent take keeps the rung and starts a new take.
    await ctx.takeToRecap({ jobId: "job-6", seconds: 30, f0s: [200, 200, 200, 200, 200] });
    const clientsBeforeRetry = ctx.clients.length;
    await ctx.click(ctx.ui.tryAgainBtn);
    await drain();
    const afterTryAgain = {
      label: label(), newTake: ctx.clients.length === clientsBeforeRetry + 1,
      deleted: ctx.callsOf("deleteSession").map((call) => call[0]),
    };
    ctx.client.cb.onStarted({});
    await ctx.sing([200, 200, 200, 200, 200]);
    ctx.clock.now += 10_000;
    await ctx.click(ctx.ui.transportBtn);
    ctx.client.cb.onStopped("job-7");
    await drain();
    await ctx.click(ctx.ui.saveBtn);
    const afterSaveAfterRetry = label();
    // Finish the remaining rungs.
    await ctx.takeToRecap({ jobId: "job-4", seconds: 10, f0s: [200, 200, 200, 200, 200] });
    await ctx.click(ctx.ui.saveBtn);
    await ctx.takeToRecap({ jobId: "job-5", seconds: 10, f0s: [200, 200, 200, 200, 200] });
    await ctx.click(ctx.ui.saveBtn);
    const context = text(ctx.ui.sessionContext);
    await ctx.click(ctx.ui.freePracticeLink);
    return {
      running, recapLocked, labelAfterLockedClick, labelAfterRecapPick, afterSave,
      record: { stage_kind: record.stage_kind, plan_id: record.plan_id,
        exercise_id: record.exercise_id, self_rating: record.self_rating },
      emptySaveShown, afterEmptyDiscard, afterRealDiscard, afterTryAgain, afterSaveAfterRetry,
      completeContext: context, completeEntryTitle: text(ctx.ui.sessionEntryTitle),
    };
  },

  async onset_frame_is_gated_from_the_take() {
    const ctx = await boot();
    await ctx.startTake();
    // Alternating single voiced frames: each is an onset the gate refuses.
    ctx.client.cb.onPacket(silent());
    ctx.client.cb.onPacket(voiced(200));
    ctx.client.cb.onPacket(silent());
    ctx.client.cb.onPacket(voiced(200));
    ctx.client.cb.onPacket(silent());
    await drain();
    ctx.clock.now += 5_000;
    await ctx.click(ctx.ui.transportBtn);
    ctx.client.cb.onStopped("job-1");
    await drain();
    return {
      recap: snapshot(ctx),
      stats: Array.from(ctx.ui.summaryStats.children).map((c) => c.textContent),
    };
  },

  async voicing_gate_rearms_for_each_take() {
    const ctx = await boot();
    await ctx.takeToRecap({ f0s: [200, 200, 200, 200, 200] }); // ends voiced
    await ctx.click(ctx.ui.discardBtn);
    await ctx.startTake();
    ctx.client.cb.onPacket(voiced(200)); // the new take's first voiced frame
    ctx.client.cb.onPacket(silent());
    await drain();
    ctx.clock.now += 5_000;
    await ctx.click(ctx.ui.transportBtn);
    ctx.client.cb.onStopped("job-2");
    await drain();
    return { recap: snapshot(ctx) };
  },

  async ambiguous_pitch_holds_the_gauge() {
    const ctx = await boot();
    await ctx.startTake();
    await ctx.sing([200, 200, 200]);
    const before = gauges(ctx)[0].numeral;
    ctx.clock.now += 500; // past the numeral's refresh pacing
    ctx.client.cb.onPacket(voiced(230, { frame: { reasons: ["live_preview", "pitch_ambiguous"] } }));
    await drain();
    return { before, afterAmbiguous: gauges(ctx)[0].numeral };
  },

  async hear_the_target_renders_each_vowel_and_locks_during_a_take() {
    const released = [];
    let renders = 0;
    const ctx = await boot({ ops: {
      getCapabilities: synthesisCapabilities,
      synthesizeSketch: () => {
        renders += 1;
        return Promise.resolve(sketchResult(`blob:sketch-${renders}`, released));
      },
    } });
    const idle = sketchView(ctx);
    await ctx.click(ctx.ui.sketchButtons.i);
    const ee = sketchView(ctx);
    // A reference already playing when Start is pressed stops.
    playing(ctx.ui.sketchAudio);
    await ctx.click(ctx.ui.transportBtn);
    const starting = { ...sketchView(ctx), paused: ctx.ui.sketchAudio.paused };
    ctx.client.cb.onStarted({});
    await drain();
    const running = sketchView(ctx);
    await ctx.click(ctx.ui.transportBtn);
    const finishing = sketchView(ctx);
    ctx.client.cb.onStopped("job-1");
    await drain();
    return {
      idle, ee, starting, running, finishing, recap: sketchView(ctx),
      released, requests: ctx.callsOf("synthesizeSketch"),
    };
  },

  // The browser build: the sketch renders on opening Practice only when the runtime is
  // installed; otherwise, or after the runtime was removed, a vowel press asks first.
  async hear_the_target_asks_before_the_browser_runtime_downloads() {
    const run = async (installed) => {
      let renders = 0;
      const device = { runtimeInstalled: async () => installed.now, runtimeDownloadSize: async () => (installed.now ? 0 : 22_400_000) };
      const ctx = await boot({
        application: async (M) => { M.installDevice(device); return M.application; },
        ops: {
          getCapabilities: synthesisCapabilities,
          synthesizeSketch: () => { renders += 1; return Promise.resolve(sketchResult(`blob:sketch-${renders}`, [])); },
        },
      });
      await drain();
      const notice = () => ctx.window.document.querySelector('[aria-label="Analysis runtime download"]');
      const view = () => ({ ...sketchView(ctx), notice: notice() !== null, requests: ctx.callsOf("synthesizeSketch").length });
      return { ctx, notice, view };
    };

    const fresh = await run({ now: false });
    const freshOpened = fresh.view();
    await fresh.ctx.click(fresh.ctx.ui.sketchButtons.i);
    const freshAsked = fresh.view();
    await fresh.ctx.click([...fresh.notice().querySelectorAll("button")].find((b) => b.textContent === "Download and hear the target"));
    await drain();
    const freshAgreed = fresh.view();

    const installed = { now: true };
    const kept = await run(installed);
    const installedOpened = kept.view();
    installed.now = false; // Settings removed the runtime.
    await kept.ctx.click(kept.ctx.ui.sketchButtons.u);
    const afterRemoval = kept.view();

    // Opened without the runtime, installed from Settings, then back to Practice.
    const later = { now: false };
    const returning = await run(later);
    const beforeInstall = returning.view();
    later.now = true;
    await returning.ctx.navigate("home");
    await returning.ctx.navigate("practice");
    await drain();
    const installedFromSettings = returning.view();
    return { freshOpened, freshAsked, freshAgreed, installedOpened, afterRemoval, beforeInstall, installedFromSettings };
  },

  async hear_the_target_drops_a_render_pending_at_start() {
    const pending = [];
    const released = [];
    const ctx = await boot({ ops: {
      getCapabilities: synthesisCapabilities,
      synthesizeSketch: () => {
        const reply = deferred();
        pending.push(reply);
        return reply.promise;
      },
    } });
    await ctx.click(ctx.ui.transportBtn);
    pending[0].resolve(sketchResult("blob:stale", released));
    await drain();
    const duringTake = { src: ctx.ui.sketchAudio.getAttribute("src"), released: [...released] };
    ctx.client.cb.onStarted({});
    await drain();
    await ctx.click(ctx.ui.transportBtn);
    ctx.client.cb.onStopped("job-1");
    await drain();
    const requestsAfterTake = pending.length;
    pending[1].resolve(sketchResult("blob:fresh", released));
    await drain();
    return { duringTake, requestsAfterTake, afterTake: ctx.ui.sketchAudio.getAttribute("src") };
  },

  async hear_the_target_without_synthesis_or_a_band() {
    const plain = await boot();
    const withoutSynthesis = { shown: shown(plain.ui.sketchBlock), requests: plain.callsOf("synthesizeSketch").length };

    const sessions = defaultBootBodies().sessions;
    const bandless = await boot({
      bodies: { sessions: { ...sessions, targets: { pitch: sessions.targets.pitch } } },
      ops: { getCapabilities: synthesisCapabilities, synthesizeSketch: () => new Promise(() => {}) },
    });
    const missingBand = { shown: shown(bandless.ui.sketchBlock), requests: bandless.callsOf("synthesizeSketch").length };
    await bandless.click(bandless.ui.transportBtn);
    const missingBandDuringTake = shown(bandless.ui.sketchBlock);

    // The server answers synthesis_unavailable when the renderer is missing
    // although the capability said otherwise; the block goes away.
    const reply = deferred();
    const refused = await boot({
      ops: { getCapabilities: synthesisCapabilities, synthesizeSketch: () => reply.promise },
    });
    const beforeRefusal = shown(refused.ui.sketchBlock);
    reply.reject(new refused.M.ApplicationError("synthesis_unavailable", "klattwerk is unavailable", 503));
    await drain();
    const afterRefusal = shown(refused.ui.sketchBlock);
    // /config still lists the renderer on the next visit; the refusal holds.
    await refused.navigate("home");
    await refused.navigate("practice");
    await drain();
    return {
      withoutSynthesis, missingBand, missingBandDuringTake, beforeRefusal, afterRefusal,
      afterRevisit: { shown: shown(refused.ui.sketchBlock), requests: refused.callsOf("synthesizeSketch").length },
      refusalWarnings: warnLogs(refused),
    };
  },

  async hear_the_target_reports_a_failed_render_once() {
    const released = [];
    let renders = 0;
    const ctx = await boot({ ops: {
      getCapabilities: synthesisCapabilities,
      // "ah" renders; every later request fails.
      synthesizeSketch: () => {
        renders += 1;
        return renders === 1
          ? Promise.resolve(sketchResult("blob:ah", released))
          : Promise.reject(new Error("render failed"));
      },
    } });
    await drain();
    playing(ctx.ui.sketchAudio);
    await ctx.click(ctx.ui.sketchButtons.i);
    await drain();
    const afterFailure = {
      renders, note: text(ctx.ui.sketchNote), playerShown: shown(ctx.ui.sketchAudio),
      src: ctx.ui.sketchAudio.getAttribute("src"), paused: ctx.ui.sketchAudio.paused, released: [...released],
    };
    // Picking a vowel asks again.
    await ctx.click(ctx.ui.sketchButtons.i);
    await drain();
    return { afterFailure, rendersAfterPick: renders };
  },

  async new_take_starts_every_counter_fresh() {
    const ctx = await boot();
    await ctx.takeToRecap();
    const recap = snapshot(ctx);
    const recapTrace = ctx.ui.trace.getAttribute("d");
    await ctx.click(ctx.ui.saveBtn);
    const afterSave = snapshot(ctx);
    await ctx.startTake();
    const newTake = snapshot(ctx);
    return { recap, recapTrace, afterSave, newTake, newTakeTrace: ctx.ui.trace.getAttribute("d") };
  },

  async unchanged_live_repaint_writes_nothing() {
    const bodies = {
      ...guidedBodies(),
      preferences: {
        ...defaultBootBodies().preferences,
        layout: { practice: [{ id: "ring", type: "ring", fields: ["f0", "formant_dispersion"] }] },
      },
    };
    const ctx = await boot({ bodies });
    await ctx.pick("phrase-read");
    await ctx.startTake();
    [true, true, false, true, true].forEach((within, i) => {
      ctx.client.cb.onPacket(voiced(191, {
        resonance: { formant_dispersion_hz: 1234 }, exercise: exerciseScore("phrase-read", i, within),
      }));
    });
    await drain();
    const observer = new ctx.window.MutationObserver(() => {});
    observer.observe(ctx.window.document.body, {
      subtree: true, childList: true, attributes: true, characterData: true,
    });
    ctx.hooks.renderLive();
    const unchanged = observer.takeRecords().length;
    const durationBefore = text(ctx.ui.durationText);
    ctx.clock.now += 2_000;
    ctx.hooks.renderLive();
    const afterClockTick = observer.takeRecords().length;
    observer.disconnect();
    return {
      gauges: ctx.state.gauges.length,
      contourActive: ctx.state.contour.active,
      unchanged,
      durationBefore,
      durationAfter: text(ctx.ui.durationText),
      afterClockTick,
    };
  },
};

function closeWindow(window) {
  if (!OPEN_WINDOWS.delete(window)) return;
  window.close();
}

async function main() {
  const only = process.argv.slice(2);
  const results = {};
  for (const [name, run] of Object.entries(CASES)) {
    if (only.length && !only.includes(name)) continue;
    try {
      results[name] = await run();
    } catch (err) {
      throw new Error(`case ${name} failed: ${err.stack || err.message}`);
    } finally {
      for (const window of OPEN_WINDOWS) window.close();
      OPEN_WINDOWS.clear();
    }
  }
  await new Promise((res, rej) => process.stdout.write(JSON.stringify(results), (e) => (e ? rej(e) : res())));
}

main().catch((err) => {
  for (const window of OPEN_WINDOWS) window.close();
  process.stderr.write(`harness failed: ${err.stack || err.message}\n`);
  process.exit(1);
});
