// jsdom harness for the app shell around the surfaces: the hash routes, the desktop
// header and the phone tab bar, booted from index.html the way a page load boots them.
//
// Usage: node shell_routes.mjs <case>   (prints "OK" on success)
// Each case boots a fresh shell and self-asserts; see CASES at the bottom.

import assert from "node:assert";

import { VirtualConsole } from "jsdom";

import { bootAppShell, exitOnUnhandledRejection } from "./app-shell.mjs";
import { bootBodyKey, defaultBootBodies, jsonResponse } from "./boot-fetch.mjs";
import { sessionPayload } from "./studio_app_fixture.mjs";

exitOnUnhandledRejection();

// The boot bodies, plus one saved session for any /sessions/<id>.
async function fetchStub(input) {
  const url = typeof input === "string" ? input : input.url;
  const session = new URL(url, "http://localhost").pathname.match(/^\/api\/v1\/sessions\/([^/]+)$/);
  if (session && session[1] !== "similarity-trajectory") return jsonResponse(sessionPayload(session[1]));
  const key = bootBodyKey(url);
  if (key) return jsonResponse(defaultBootBodies()[key]);
  throw new Error(`shell_routes harness has no route for ${url}`);
}

// jsdom queues hashchange as a task, so each round yields to timers as well as to promises.
async function drain(rounds = 10) {
  for (let i = 0; i < rounds; i += 1) {
    await new Promise((r) => setTimeout(r, 0));
    await new Promise((r) => setImmediate(r));
  }
}

async function boot(hash) {
  const virtualConsole = new VirtualConsole();
  virtualConsole.on("jsdomError", (err) => process.stderr.write(`[jsdom] ${err.message}\n`));
  virtualConsole.on("error", (...args) => process.stderr.write(`[console.error] ${args.map(String).join(" ")}\n`));
  const dom = await bootAppShell({
    // An http origin: jsdom refuses history.replaceState on file: URLs.
    url: "http://localhost/index.html#" + hash,
    virtualConsole,
    beforeParse(window) {
      window.fetch = fetchStub;
      window.EventSource = class { addEventListener() {} close() {} };
      // jsdom implements no media playback; Studio pauses its player when a session opens.
      window.HTMLMediaElement.prototype.pause = function () {};
    },
  });
  await drain();
  return { window: dom.window, doc: dom.window.document };
}

async function setHash(window, hash) {
  window.location.hash = hash;
  await drain();
}

// Studio's old routes open Studio: #analyze/<id> boots into #studio/<id> with that session, and
// a later #analyze link becomes #studio without a history entry for the old hash.
async function legacyRouteRedirects() {
  const { window, doc } = await boot("analyze/s1");
  assert.strictEqual(window.location.hash, "#studio/s1");
  assert.strictEqual(doc.getElementById("transport-title").textContent, "s1.wav");
  const entries = window.history.length;
  await setHash(window, "analyze");
  assert.strictEqual(window.location.hash, "#studio");
  assert.strictEqual(window.history.length, entries + 1, "only the #analyze navigation adds an entry");
  assert.ok(!doc.getElementById("analyzer-view").classList.contains("hidden"), "Studio stays shown");
}

function current(doc, selector) {
  return [...doc.querySelectorAll(selector)].filter((node) => node.getAttribute("aria-current") === "page")
    .map((node) => node.textContent.trim());
}
const circleLabel = (doc) => doc.querySelector(".va-tabbar .va-tab--practice").textContent.trim();
const circleName = (doc) => doc.querySelector(".va-tabbar .va-tab--practice").getAttribute("aria-label");

// On each route exactly one nav item is the current page. Settings has no desktop nav link, so
// on #settings none is current there and the tab bar's Settings is. The circle reads Practice
// off Practice and Start on it.
async function currentPage() {
  const { window, doc } = await boot("home");
  const expected = [
    ["home", ["Home"], ["Home"], "Practice"],
    ["studio", ["Studio"], ["Studio"], "Practice"],
    ["studio/s1", ["Studio"], ["Studio"], "Practice"],
    ["practice", ["Practice"], [], "Start"],
    ["settings", [], ["Settings"], "Practice"],
  ];
  for (const [hash, desktop, tabs, circle] of expected) {
    await setHash(window, hash);
    assert.deepStrictEqual(current(doc, ".va-header a"), desktop, `#${hash} in the header`);
    assert.deepStrictEqual(current(doc, ".va-tabbar a"), tabs, `#${hash} in the tab bar`);
    assert.strictEqual(circleLabel(doc), circle, `the circle on #${hash}`);
    // On Practice the circle is a second Start, so its name says which.
    assert.strictEqual(circleName(doc), circle === "Start" ? "Start a take" : null, `the circle's name on #${hash}`);
  }
  // An unknown route shows Home.
  await setHash(window, "nowhere");
  assert.deepStrictEqual(current(doc, ".va-header a"), ["Home"]);
}

// The circle off Practice opens Practice, which waits at Start without asking for the
// microphone; on Practice it starts a take as Practice's own Start does.
async function circleOpensPracticeReady() {
  let microphoneRequests = 0;
  const { window, doc } = await boot("home");
  window.navigator.mediaDevices = { getUserMedia: () => { microphoneRequests += 1; return new Promise(() => {}); } };
  doc.querySelector(".va-tab--practice").click();
  await drain();
  assert.strictEqual(window.location.hash, "#practice");
  assert.ok(!doc.getElementById("practice-view").classList.contains("hidden"), "Practice is shown");
  assert.strictEqual(circleLabel(doc), "Start");
  assert.strictEqual(microphoneRequests, 0, "opening Practice asks for no microphone");
}

// The theme toggle is named for what it does next and flips the theme.
async function themeToggle() {
  const { doc } = await boot("home");
  const toggle = doc.querySelector('.va-header button[aria-label^="Switch to"]');
  const theme = () => doc.documentElement.getAttribute("data-theme");
  assert.strictEqual(theme(), "dark");
  assert.strictEqual(toggle.getAttribute("aria-label"), "Switch to light theme");
  toggle.click();
  assert.strictEqual(theme(), "light");
  assert.strictEqual(toggle.getAttribute("aria-label"), "Switch to dark theme");
}

// The Offline chip shows while the browser reports no connection and asks the offline notice
// to open again when pressed. The notice itself is the browser build's (offline-notice.ts).
async function offlineChip() {
  const { window, doc } = await boot("home");
  const offlineChip = [...doc.querySelectorAll(".va-header .va-chip")].find((node) => node.textContent === "Offline");
  let online = true;
  Object.defineProperty(window.navigator, "onLine", { get: () => online });
  assert.strictEqual(offlineChip.hidden, true);
  online = false;
  window.dispatchEvent(new window.Event("offline"));
  assert.strictEqual(offlineChip.hidden, false);
  assert.strictEqual(doc.querySelector(".va-notice--offline"), null, "the server build shows no offline notice");
  let reopened = 0;
  window.addEventListener("va-offline-notice", () => { reopened += 1; });
  offlineChip.click();
  assert.strictEqual(reopened, 1);
  online = true;
  window.dispatchEvent(new window.Event("online"));
  assert.strictEqual(offlineChip.hidden, true);
}

// The phone header's Back state: a back button reading the page it returns to, a title and up to
// two trailing actions; the Running state shows what Practice puts in the slot. Clearing either
// returns the header to the page's own state.
async function headerStates() {
  const { window, doc } = await boot("studio/s1");
  const { shell } = window.vaTestModules;
  const top = doc.querySelector("body > header.va-header");
  let backs = 0;
  const extra = (label) => Object.assign(doc.createElement("button"), { textContent: label });
  shell.setBack({ label: "Library", title: "s1.wav", onBack: () => { backs += 1; },
    actions: [extra("Add recording"), extra("More"), extra("Third")] });
  assert.strictEqual(top.dataset.state, "back");
  const back = top.querySelector(".va-header__back");
  assert.strictEqual(back.hidden, false);
  assert.strictEqual(back.getAttribute("aria-label"), "Back to Library");
  assert.strictEqual(back.textContent, "Library");
  assert.strictEqual(top.querySelector(".va-header__title").textContent, "s1.wav");
  assert.deepStrictEqual([...top.querySelectorAll(".va-header__actions button")].map((b) => b.textContent),
    ["Add recording", "More"], "two trailing actions at most");
  back.click();
  assert.strictEqual(backs, 1);
  shell.setHeaderSlot(extra("Free practice"));
  assert.strictEqual(top.dataset.state, "running", "a running take wins over Back");
  assert.strictEqual(top.querySelector(".va-header__slot").textContent, "Free practice");
  shell.setHeaderSlot(null);
  shell.setBack(null);
  assert.strictEqual(top.dataset.state, "rest");
  assert.strictEqual(back.hidden, true);
}

const CASES = {
  "header-states": headerStates,
  "legacy-route-redirects": legacyRouteRedirects,
  "current-page": currentPage,
  "circle-opens-practice-ready": circleOpensPracticeReady,
  "theme-toggle": themeToggle,
  "offline-chip": offlineChip,
};

const name = process.argv[2];
if (!CASES[name]) {
  process.stderr.write(`usage: node shell_routes.mjs <${Object.keys(CASES).join("|")}>\n`);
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
