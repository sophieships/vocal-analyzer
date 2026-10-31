// Microphone cases for practice_interruption_flow.mjs (SYSTEM-STATES.md §4 "Microphone"): the
// sheet before the browser's first prompt, the recovery page for a blocked or missing microphone,
// Take settings' Microphone choice and the idle input level, which the transport shows too. Each boots a browser that can capture
// (installMicrophone); tests/test_web/test_practice_interruptions_js.py asserts on them.

import { boot, deferred, drain, text } from "./practice_flow_fixture.mjs";
import { buttonKind, notices, press } from "./practice_notices.mjs";

// A browser that can capture: `mic.permission` is what the Permissions API reports ('prompt',
// 'granted' or 'denied'); getUserMedia records each request's constraints in `mic.requests`,
// throws an Error named `mic.refuse` when set, waits on `mic.hold` when set, and turns the
// permission to granted when it succeeds. Inputs list as `mic.devices`, unnamed until the
// permission is granted. The idle level reads a constant `mic.amplitude` from each frame the case
// runs from `mic.frames`. Every track opened is kept in `mic.tracks`.
function installMicrophone(window, mic) {
  Object.assign(mic, { requests: [], tracks: [], frames: [], ...mic });
  Object.defineProperty(window, "isSecureContext", { configurable: true, value: true });
  Object.defineProperty(window.document, "visibilityState", { configurable: true, get: () => "visible" });
  Object.defineProperty(window.navigator, "mediaDevices", { configurable: true, value: {
    async getUserMedia(constraints) {
      mic.requests.push(JSON.parse(JSON.stringify(constraints)));
      if (mic.hold) await mic.hold.promise;
      if (mic.refuse) throw Object.assign(new window.Error(mic.refuse), { name: mic.refuse });
      mic.permission = "granted";
      const track = { stopped: false, stop() { this.stopped = true; } };
      mic.tracks.push(track);
      return { getTracks: () => [track] };
    },
    async enumerateDevices() {
      return mic.devices.map((device) => (mic.permission === "granted" ? device : { ...device, deviceId: "", label: "" }));
    },
    addEventListener() {},
  } });
  Object.defineProperty(window.navigator, "permissions", { configurable: true, value: {
    query: async () => ({ state: mic.permission }),
  } });
  window.AudioWorkletNode = class {};
  window.AudioContext = class {
    createAnalyser() { return { fftSize: 0, getFloatTimeDomainData: (samples) => samples.fill(mic.amplitude) }; }
    createMediaStreamSource() { return { connect() {} }; }
    close() { return Promise.resolve(); }
  };
  window.requestAnimationFrame = (callback) => mic.frames.push(callback);
  window.cancelAnimationFrame = (id) => { mic.frames[id - 1] = null; };
}

const bootWith = (mic) => boot({ beforeParse: (window) => installMicrophone(window, mic) });

const DEVICES = [
  { kind: "audioinput", deviceId: "default", label: "Default - Built-in Microphone" },
  { kind: "audioinput", deviceId: "usb", label: "USB Microphone" },
  { kind: "audiooutput", deviceId: "speakers", label: "Built-in Speakers" },
];

function sheet(ctx) {
  const node = ctx.window.document.querySelector(".va-mic-sheet");
  if (!node) return null;
  return {
    label: node.getAttribute("aria-label"),
    title: text(node.querySelector(".va-sheet__title")),
    buttons: [...node.querySelectorAll("button")].map(buttonKind),
    focused: text(ctx.window.document.activeElement),
  };
}

// Take settings' Microphone field (built once, whether or not the sheet is open) and the
// transport's right end: the microphone's name and level there; a hidden part reads null.
function picker(ctx) {
  const field = ctx.ui.takeSettings.microphone;
  const select = field.querySelector("select");
  const shown = (node, read) => (node.hidden ? null : read(node));
  const right = ctx.ui.transport.root;
  return {
    name: text(select.selectedOptions[0]),
    choices: [...select.options].map((option) => text(option)),
    chooses: !select.disabled,
    level: shown(field.querySelector(".va-mic__level"), () => field.querySelector(".va-mic__fill").style.width),
    transport: shown(right.querySelector(".va-transport__device"), text),
    transportLevel: shown(right.querySelector(".va-transport__level"), () => right.querySelector(".va-transport__fill").style.width),
  };
}

function recovery(ctx) {
  const root = ctx.window.document.querySelector(".va-mic-recovery");
  const heading = root.querySelector(".va-mic-recovery__heading");
  return {
    problem: ctx.ui.main.dataset.micProblem ?? null,
    title: text(root.querySelector(".va-notice__title")),
    focused: ctx.window.document.activeElement === root.querySelector(".va-notice"),
    heading: heading ? text(heading) : null,
    steps: [...root.querySelectorAll(".va-mic-recovery__steps li")].map(text),
    other: root.querySelector("select") ? [...root.querySelector("select").options].map((option) => text(option)) : [],
    reveal: [...root.querySelectorAll("button")].map(buttonKind),
    links: [...root.querySelectorAll("a")].map((node) => [text(node), node.getAttribute("href")]),
    circle: text(ctx.ui.transport.root.querySelector(".va-transport__label")),
    transport: [".va-transport__title", ".va-transport__caption"].map((selector) => text(ctx.ui.transport.root.querySelector(selector))),
  };
}

export const MICROPHONE_CASES = {
  // The first Start explains the microphone before the browser asks; Not now asks nothing and
  // gives focus back to Start; Allow microphone waits on the browser's prompt, then starts.
  async microphone_sheet_before_the_first_prompt() {
    const mic = { permission: "prompt", devices: DEVICES, amplitude: 0.1 };
    const ctx = await bootWith(mic);
    const doc = ctx.window.document;
    const before = picker(ctx);
    ctx.ui.transportBtn.focus();
    await ctx.click(ctx.ui.transportBtn);
    const asked = { sheet: sheet(ctx), requests: mic.requests.length, clients: ctx.clients.length };
    await press(ctx, doc.querySelector(".va-mic-sheet"), "Not now");
    const declined = {
      sheet: sheet(ctx), requests: mic.requests.length, clients: ctx.clients.length,
      focusOnStart: doc.activeElement === ctx.ui.transportBtn,
    };
    mic.hold = deferred();
    ctx.ui.transportBtn.focus();
    await ctx.click(ctx.ui.transportBtn);
    await press(ctx, doc.querySelector(".va-mic-sheet"), "Allow microphone");
    const waiting = { notices: notices(ctx), clients: ctx.clients.length };
    mic.hold.resolve();
    await drain();
    const focusBack = doc.activeElement === ctx.ui.transportBtn;
    ctx.client.cb.onStarted({});
    await drain();
    const started = {
      notices: notices(ctx), clients: ctx.clients.length, released: mic.tracks.map((track) => track.stopped),
      picker: picker(ctx), deviceId: ctx.client.starts[0].deviceId ?? null, focusBack,
    };
    return { before, asked, declined, waiting, started };
  },

  // A blocked microphone puts the steps for this browser in the gauge's place, with steps for the
  // others behind a Quiet button that gives way to a browser Select, an upload link and Try again
  // on the circle. Allowing it in the browser and pressing Try again starts the take.
  async microphone_blocked_shows_the_steps() {
    const mic = { permission: "denied", refuse: "NotAllowedError", devices: DEVICES, amplitude: 0.1 };
    const ctx = await bootWith(mic);
    ctx.ui.transportBtn.focus();
    await ctx.click(ctx.ui.transportBtn);
    const blocked = { ...recovery(ctx), sheet: sheet(ctx), clients: ctx.clients.length };
    await press(ctx, ctx.window.document.querySelector(".va-mic-recovery"), "Steps for another browser");
    const other = ctx.window.document.querySelector(".va-mic-recovery").querySelector("select");
    const revealed = { ...recovery(ctx), selectFocused: ctx.window.document.activeElement === other };
    other.value = "firefox";
    other.dispatchEvent(new ctx.window.Event("change"));
    const firefox = recovery(ctx);
    other.value = "safari";
    other.dispatchEvent(new ctx.window.Event("change"));
    const safari = recovery(ctx);
    Object.assign(mic, { permission: "granted", refuse: null });
    await ctx.click(ctx.ui.transportBtn);
    const retried = {
      focusOnStart: ctx.window.document.activeElement === ctx.ui.transportBtn,
      problem: ctx.ui.main.dataset.micProblem ?? null, recoveryEmpty: ctx.window.document.querySelector(".va-mic-recovery").childElementCount === 0,
      clients: ctx.clients.length,
    };
    return { blocked, revealed, firefox, safari, retried };
  },

  // No microphone: the same page without steps, and the Microphone field says so.
  async microphone_missing_says_so() {
    const mic = { permission: "prompt", refuse: "NotFoundError", devices: [], amplitude: 0.1 };
    const ctx = await bootWith(mic);
    ctx.ui.transportBtn.focus();
    await ctx.click(ctx.ui.transportBtn);
    await press(ctx, ctx.window.document.querySelector(".va-mic-sheet"), "Allow microphone");
    return { missing: { ...recovery(ctx), clients: ctx.clients.length, notices: notices(ctx) }, picker: picker(ctx) };
  },

  // Once the site may use the microphone, the field names it and offers the others, the idle
  // level follows it, and a take starts on the one chosen. A take, or leaving Practice, lets go of
  // the level's microphone.
  async microphone_choice_and_idle_level() {
    const mic = { permission: "granted", devices: DEVICES, amplitude: 0.1 };
    const ctx = await bootWith(mic);
    await drain();
    mic.frames.at(-1)();
    const idle = { picker: picker(ctx), requests: mic.requests.length };
    const select = ctx.ui.takeSettings.microphone.querySelector("select");
    select.value = "usb";
    select.dispatchEvent(new ctx.window.Event("change"));
    await drain();
    const chosen = {
      picker: picker(ctx), firstReleased: mic.tracks[0].stopped,
      request: mic.requests.at(-1).audio.deviceId ?? null,
    };
    await ctx.click(ctx.ui.transportBtn);
    ctx.client.cb.onStarted({});
    await drain();
    const taking = { picker: picker(ctx), deviceId: ctx.client.starts[0].deviceId, released: mic.tracks.map((track) => track.stopped) };
    await ctx.click(ctx.ui.transportBtn);
    ctx.client.cb.onStopped(null);
    await drain();
    const afterTake = { level: picker(ctx).level, open: mic.tracks.filter((track) => !track.stopped).length };
    await ctx.navigate("progress");
    const away = { level: picker(ctx).level, open: mic.tracks.filter((track) => !track.stopped).length };
    return { idle, chosen, taking, afterTake, away };
  },
};
