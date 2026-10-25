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

const CASES = {
  "legacy-route-redirects": legacyRouteRedirects,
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
