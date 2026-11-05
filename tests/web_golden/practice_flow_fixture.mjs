// Shared helpers for practice_flow.mjs: the fake realtime client, the booted
// Practice surface with recording application fakes, and the readers cases use
// to report what the user saw.

import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

import { VirtualConsole } from "jsdom";

import { bootAppShell, installClock } from "./app-shell.mjs";
import { savedNotice } from "./saved-notice.mjs";
import { bootBodyKey, defaultBootBodies, jsonResponse } from "./boot-fetch.mjs";
import { chooseSetting } from "./practice-take-settings.mjs";

const HERE = dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = resolve(HERE, "..", "..");
// The guided-ladder exercise library (four exercises, one per stage kind, and
// a four-stage session plan) shared with the surface_render scenarios.
export const GUIDED_EXERCISES = JSON.parse(readFileSync(
  resolve(REPO_ROOT, "tests/fixtures/web/surfaces/practice_guided_ladder.json"), "utf8",
)).fetch.exercises;
// A saved report as a backup carries it; the exercise library reads only its analysis.
export const SAVED_REPORT = {
  analysis: {
    audio_info: { duration_seconds: 1, sample_rate: 16000, num_channels: 1, file_path: "voice.wav" },
    pitch: { mean: 200, median: 200, min: 180, max: 220, std_dev: 10, range: 40, percentage_voiced: 1 },
    formants: {}, harmonicity: { mean_hnr_db: null }, spectral_tilt: null,
  },
  timeline: { duration: 1, pitch_contour: [[0, null]], formant_tracks: [], intensity_contour: [], waveform_samples: [], waveform_sample_rate: 4000 },
  metrics: [],
};
export const OPEN_WINDOWS = new Set();

export function deferred() {
  let resolveIt;
  let rejectIt;
  const promise = new Promise((res, rej) => { resolveIt = res; rejectIt = rej; });
  return { promise, resolve: resolveIt, reject: rejectIt };
}

export async function drain(rounds = 20) {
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
// navigate to #practice. `options.beforeParse(window)` adds to the page's globals before the
// app loads. `options.bodies` overrides boot fetch bodies;
// `options.pendingPreferences` holds the preferences GET until
// ctx.resolvePreferences(); `options.application(M, window)` returns the application
// to install; `options.ops` overrides individual application operations
// before Practice activates. `options.origin` is the page's origin, http://localhost by default.
export async function boot(options = {}) {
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
    // Boot on Recordings: Practice builds its surface when its route first shows, and a case
    // registers its practice modules before it navigates there.
    url: (options.origin ?? "http://localhost") + "/index.html#recordings",
    virtualConsole,
    beforeParse(window) {
      installClock(window, () => clock.now);
      if (options.beforeParse) options.beforeParse(window);
      // jsdom lacks structuredClone; the preference store clones through it.
      window.structuredClone = structuredClone;
      window.EventSource = class { addEventListener() {} close() {} };
      // jsdom implements no media playback; Recordings pauses its player when the route changes.
      window.HTMLMediaElement.prototype.pause = function () {};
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
  // The fake server's newest analysis of the take, which it lists as the record's session.
  let analysis = null;
  const serverRecord = (body) => ({ ...body, id: body.record_id, session_id: analysis });
  const ops = {
    submitHeldJob: (id) => Promise.resolve({ job_id: id }),
    hasAnalysis: () => Promise.resolve(true),
    finalizeRecording: () => { analysis = "recovered-job"; return Promise.resolve({ job_id: "recovered-job" }); },
    createPracticeRecord: (body) => Promise.resolve(serverRecord(body)),
    deleteSession: () => Promise.resolve(),
    jobAudio: (id) => Promise.resolve({ url: `blob:${id}`, release() {} }),
    // The native server by default; `environment` picks the browser build,
    // where live capture waits for a running analysis.
    getCapabilities: () => Promise.resolve({
      environment: options.environment || "http", analysis: true, live: true, cancel: false, optional: {},
      ...(options.environment === "browser"
        ? { analysisMaxSeconds: 120, liveMaxSeconds: 120 } : { analysisMaxSeconds: null, liveMaxSeconds: 600 }),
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
    // A take that stops into a held job makes that job the fake server's newest analysis of the take.
    const client = new FakeClient({ ...callbacks, onStopped: (jobId, ...rest) => {
      if (jobId) analysis = jobId;
      return callbacks.onStopped(jobId, ...rest);
    } });
    if (startResults.length) client.startResult = startResults.shift();
    clients.push(client);
    return client;
  };
  // The shared realtime config enables every realtime metric.
  M.app.getRealtimeConfig = async () => ({
    schema_version: "realtime-config-v1",
    enabled_metrics: ["levels", "pitch", "rolling_pitch", "sibilants", "quality", "resonance"],
  });
  const refreshes = { studio: 0 };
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
    // Discard the recap's take: Discard, then the Confirm sheet's Discard the take.
    async discard() {
      await ctx.click(hooks.ui.discardBtn);
      await ctx.click(confirmButton(window, "Discard the take"));
    },
    async pick(value) {
      const select = hooks.ui.exerciseSelect;
      select.value = value;
      select.dispatchEvent(new window.Event("change", { bubbles: true }));
      await drain();
    },
    // Choose the live gauges through Take settings' Show.
    chooseMetric: (label) => chooseSetting(window, "Show", label, ctx.click),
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
    serverRecord,
  };
  await ctx.navigate("practice");
  return ctx;
}

export function mergePrefs(base, patch) {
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

export function voiced(f0, extra = {}) {
  return {
    frame: { voiced: true, f0_hz: f0, duration_s: 1.0, rms_dbfs: -18, ...(extra.frame || {}) },
    ...(extra.resonance ? { resonance: extra.resonance } : {}),
    ...(extra.input ? { input: extra.input } : {}),
    ...(extra.exercise ? { exercise: extra.exercise } : {}),
  };
}

// One realtime ExerciseFrameScore for a pitch exercise.
export function exerciseScore(exerciseId, timestampS, withinTarget) {
  return {
    schema_version: "exercise-score-v1", exercise_id: exerciseId, timestamp_s: timestampS,
    metric: "pitch_hz", target_value: 190, observed_value: withinTarget ? 191 : 240,
    error: withinTarget ? 1 : 50, within_target: withinTarget, score: withinTarget ? 0.95 : 0.1,
    reasons: ["live_preview"],
  };
}

export function silent() {
  return { frame: { voiced: false, f0_hz: null, duration_s: 1.0, rms_dbfs: -60 } };
}

// Visible unless the node or an ancestor is display:none or carries the
// router's `hidden` class.
export function shown(node) {
  if (!node || !node.isConnected) return false;
  // The recap's actions show in the transport only while it is in its recap state (practice-recap.css).
  const actions = node.closest(".va-transport__actions");
  if (actions && !actions.parentElement.hasAttribute("data-recap")) return false;
  for (let current = node; current; current = current.parentElement) {
    if (current.style.display === "none" || current.classList.contains("hidden")) return false;
  }
  return true;
}

export function text(node) {
  return node ? node.textContent : null;
}

// The recap's numbers in reading order: each Standing's label, value, range cue and status, the
// line naming the band they were scored on, then each Stat cell's label, value and caption.
export function recapNumbers(ui) {
  const parts = (node, selectors) => selectors.map((part) => text(node.querySelector(part))).filter(Boolean).join(" ");
  const scales = Array.from(ui.recapScales.children).filter((node) => node !== ui.recapDelta)
    .map((node) => node.classList.contains("va-band-scale")
      ? parts(node, [".bs-label", ".bs-value", ".bs-overflow", ".va-status-pill"]) : text(node));
  const cells = Array.from(ui.summaryStats.children).map((node) => node.classList.contains("va-stat")
    ? parts(node, [".va-stat__label", ".va-stat__value", ".va-stat__caption"]) : text(node));
  return [...scales, ...cells];
}

// What the transport and recap show right now.
export function snapshot(ctx) {
  const { ui } = ctx;
  return {
    status: text(ui.status),
    // Start and Stop are one button: each counts as disabled unless the
    // button currently reads it and is enabled.
    startDisabled: !(text(ui.transportBtn) === "Start" && !ui.transportBtn.disabled),
    stopDisabled: !(text(ui.transportBtn) === "Stop" && !ui.transportBtn.disabled),
    selectDisabled: ui.exerciseSelect.disabled,
    // The transport: its state's title until the voice starts, then its time and, in Guide, the
    // time inside the band. A hidden part reads null.
    transportRunning: ui.transport.root.hasAttribute("data-running"),
    transportTitle: ui.transport.root.querySelector(".va-transport__title").hidden
      ? null : text(ui.transport.root.querySelector(".va-transport__title")),
    transportTime: ui.transport.root.querySelector(".va-transport__time").hidden
      ? null : text(ui.transport.root.querySelector(".va-transport__time")),
    inBand: ui.transport.root.querySelector(".va-transport__band").hidden
      ? null : text(ui.transport.root.querySelector(".va-transport__band")),
    recapShown: shown(ui.recapPanel),
    gaugesShown: shown(ui.gaugePanel),
    headline: text(ui.summaryHeadline),
    stats: recapNumbers(ui),
    recapDelta: Array.from(ui.recapDelta.children).map(text).join(" | ") || null,
    saveShown: shown(ui.saveBtn),
    primaryAction: [ui.discardBtn, ui.saveBtn]
      .filter((btn) => shown(btn) && btn.classList.contains("va-btn--primary")).map(text),
    takeQualityNote: shown(ui.takeQualityNote) && !ui.takeQualityNote.hidden ? text(ui.takeQualityNote) : null,
    saveDisabled: ui.saveBtn.disabled,
    discardDisabled: ui.discardBtn.disabled,
    saveError: shown(ui.saveError) ? text(ui.saveError) : null,
    savedNotice: savedNotice(ui)?.summary ?? null,
    targetText: text(bandLine(ui, "value")),
  };
}

// A part of the pitch gauge's band line ("label", "value", "edit"), or null without a pitch gauge.
export function bandLine(ui, part) {
  return ui.gaugesRow.querySelector(".va-band-line__" + part);
}

export function gauges(ctx) {
  return ctx.state.gauges.map((g) => {
    const [hi, lo] = [...g.root.querySelectorAll(".lg-edge")];
    return {
      title: g.def.title,
      numeral: text(g.hz),
      unit: text(g.root.querySelector(".lg-unit")),
      lo: text(lo),
      hi: text(hi),
      edgesHidden: lo.hidden && hi.hidden,
      zoneShown: !g.root.querySelector(".lg-zone").hidden,
      pill: text(g.pill),
      status: g.view.root.getAttribute("data-status"),
      spoken: text(g.live),
    };
  });
}

export function lastRecord(ctx) {
  const records = ctx.callsOf("createPracticeRecord");
  return records.length ? records[records.length - 1][0] : null;
}

export function guidedBodies() {
  return { exercises: JSON.parse(JSON.stringify(GUIDED_EXERCISES)) };
}

// A fake server whose exercise list follows the saved goal: each goal's
// library carries its own Resonance Target cue and plan rationale.
export function goalServer() {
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
          .map(([key, display_name]) => ({ key, display_name, target_bands: {}, target_labels: {}, target_directions: {} })),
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
export async function goalView(ctx) {
  await ctx.pick("resonance-target");
  const cue = text(ctx.ui.cueText);
  await ctx.click(ctx.ui.sessionEntryBtn);
  return { cue, plan: text(ctx.ui.sessionContext) };
}

// Open Settings and choose the profile named `label`, which saves it.
export async function saveGoalInSettings(ctx, label) {
  await ctx.navigate("settings");
  const radio = [...ctx.window.document.querySelectorAll('[role="radio"]')]
    .find((node) => node.querySelector(".va-radio__label").textContent === label);
  await ctx.click(radio);
}

export function errorLogs(ctx) {
  return ctx.logs.filter(([level]) => level === "error").map(([, message]) => message);
}

export function warnLogs(ctx) {
  return ctx.logs.filter(([level]) => level === "warn").map(([, message]) => message);
}

export function closeWindow(window) {
  if (!OPEN_WINDOWS.delete(window)) return;
  window.close();
}

// Run each case in CASES (or only those named on the command line) and write
// {case: observations} as JSON to stdout; a failed case fails the harness.
export function runCases(CASES) {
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
}

// The open Confirm sheet's button named `label`.
export function confirmButton(window, label) {
  const button = [...window.document.querySelectorAll(".va-confirm button")].find((node) => node.textContent === label);
  if (!button) throw new Error(`no "${label}" in an open Confirm sheet`);
  return button;
}
