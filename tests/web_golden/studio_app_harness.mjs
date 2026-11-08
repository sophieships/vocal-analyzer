// The shared harness of the Studio jsdom cases (studio_app.mjs,
// studio_app_upload.mjs, studio_app_delete.mjs): a fake server, the booted shell
// with its undo-bar clock, library and notice readers, and the case runner.

import assert from "node:assert";

import { VirtualConsole } from "jsdom";

import { bootAppShell, installClock } from "./app-shell.mjs";
import { installMediaStubs } from "./media-stubs.mjs";
import { bootBodyKey, defaultBootBodies, jsonResponse } from "./boot-fetch.mjs";
import { sessionPayload, summary } from "./studio_app_fixture.mjs";

// A request body as the server would read it: JSON parsed, form fields as
// strings with files reduced to their names.
export function requestBody(body) {
  if (body == null) return null;
  if (typeof body === "string") return JSON.parse(body);
  return Object.fromEntries(
    [...body.entries()].map(([key, value]) => [key, typeof value === "string" ? value : value.name]),
  );
}

export function operationError(status, code, message, details) {
  return jsonResponse({ code, message, details: details || null }, status);
}

// The server side of one case. `library` is what GET /sessions answers;
// `handlers` may answer any other request first (return undefined to fall
// through). Every request is recorded in `calls`.
export class FakeServer {
  constructor(library) {
    this.library = library;
    this.handlers = [];
    this.calls = [];
    this.gates = {};
  }

  // Hold GET /sessions/{id} until release(id) is called.
  hold(id) {
    let open;
    const gate = new Promise((r) => { open = r; });
    this.gates[id] = { gate, open };
  }

  release(id) {
    this.gates[id].open();
  }

  bodies(method, path) {
    return this.calls.filter((c) => c.method === method && c.path === path).map((c) => c.body);
  }

  count(method, path) {
    return this.calls.filter((c) => c.method === method && c.path === path).length;
  }

  async fetch(input, init) {
    const url = typeof input === "string" ? input : input.url;
    const method = (init && init.method) || "GET";
    const path = new URL(url, "http://localhost").pathname;
    this.calls.push({ method, path, body: requestBody(init && init.body) });
    for (const handler of this.handlers) {
      const answer = await handler(method, path, init);
      if (answer !== undefined) return answer;
    }
    if (method === "GET" && path === "/api/v1/sessions") {
      if (this.library instanceof Error) throw this.library;
      return jsonResponse({ items: this.library.items, errored: this.library.errored || [], next_cursor: null });
    }
    const one = path.match(/^\/api\/v1\/sessions\/([^/]+)$/);
    if (one && method === "GET") {
      const id = decodeURIComponent(one[1]);
      if (this.gates[id]) await this.gates[id].gate;
      return jsonResponse(sessionPayload(id));
    }
    if (one && method === "DELETE") {
      const id = decodeURIComponent(one[1]);
      if (!(this.library instanceof Error)) {
        this.library = {
          items: this.library.items.filter((s) => s.id !== id),
          errored: (this.library.errored || []).filter((e) => e.id !== id),
        };
      }
      return new Response(null, { status: 204 });
    }
    if (method === "GET") {
      const key = bootBodyKey(url);
      if (key) return jsonResponse(defaultBootBodies()[key]);
    }
    throw new Error(`studio_app harness has no route for ${method} ${url}`);
  }
}

// jsdom queues hashchange as a task, so each round yields to timers as well
// as to settled promises.
export async function drain(rounds = 10) {
  for (let i = 0; i < rounds; i += 1) {
    await new Promise((r) => setTimeout(r, 0));
    await new Promise((r) => setImmediate(r));
  }
}

// `storage`: entries to seed into localStorage before the app runs, or
// "throws" for a browser whose storage access throws (private mode). `now`, when given,
// is the time `new Date()` and Date.now() read in the page. `wide` gives the page a
// 1280 px viewport's media queries (jsdom has none): the sidebar layouts, and the library as the
// reading's rail from 1024 px. `origin` is the page's origin, http://localhost by default.
export async function boot(server, storage = {}, hash = "recordings", { now, wide, origin = "http://localhost" } = {}) {
  const virtualConsole = new VirtualConsole();
  virtualConsole.on("jsdomError", (err) => process.stderr.write(`[jsdom] ${err.message}\n`));
  virtualConsole.on("error", (...args) => process.stderr.write(`[console.error] ${args.map(String).join(" ")}\n`));
  const sources = [];
  const sockets = [];
  const canvasCalls = { texts: [] };
  // The media elements' play() and pause() calls (media-stubs.mjs).
  let media;
  // The undo bar's 8 s timers (pending-deletes.ts); expireUndo() fires them.
  const undoTimers = new Map();
  const dom = await bootAppShell({
    // An http origin: jsdom refuses history.replaceState on file: URLs.
    url: origin + "/index.html#" + hash,
    virtualConsole,
    beforeParse(window) {
      if (now) installClock(window, () => now);
      if (wide) {
        window.matchMedia = (query) => ({
          matches: /min-width: (640|1024|1280)px/.test(query), media: query,
          addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {},
        });
      }
      window.fetch = (input, init) => server.fetch(input, init);
      if (storage === "throws") {
        Object.defineProperty(window, "localStorage", {
          get() { throw new window.DOMException("storage disabled", "SecurityError"); },
        });
      } else {
        for (const [key, value] of Object.entries(storage)) window.localStorage.setItem(key, value);
      }
      // Count every 2D-context call so a case can tell whether a canvas drew.
      window.HTMLCanvasElement.prototype.getContext = function () {
        return new Proxy({}, {
          get(_target, name) {
            return (...args) => {
              canvasCalls[name] = (canvasCalls[name] || 0) + 1;
              if (name === "fillText") canvasCalls.texts.push(String(args[0]));
              if (name === "measureText") return { width: String(args[0]).length * 5.4 };
            };
          },
        });
      };
      window.HTMLCanvasElement.prototype.getBoundingClientRect = function () {
        return { width: 720, height: 252, left: 0, right: 720, top: 0, bottom: 252 };
      };
      // jsdom has no layout, so it does not implement scrolling an element into view.
      window.Element.prototype.scrollIntoView = function () {};
      media = installMediaStubs(window);
      window.HTMLMediaElement.prototype.load = function () {
        window.setTimeout(() => this.dispatchEvent(new window.Event("loadedmetadata")), 0);
      };
      const realSetTimeout = window.setTimeout.bind(window);
      const realClearTimeout = window.clearTimeout.bind(window);
      let nextUndo = 0;
      window.setTimeout = (callback, delay, ...args) => {
        if (delay !== 8000) return realSetTimeout(callback, delay, ...args);
        nextUndo -= 1;
        undoTimers.set(nextUndo, () => callback(...args));
        return nextUndo;
      };
      window.clearTimeout = (handle) => {
        if (!undoTimers.delete(handle)) realClearTimeout(handle);
      };
      window.WebSocket = class {
        constructor(url) {
          this.url = url;
          sockets.push(this);
        }
        send() {}
        close() {}
      };
      window.EventSource = class {
        constructor(url) {
          this.url = url;
          this.listeners = {};
          this.closed = false;
          sources.push(this);
        }
        addEventListener(name, fn) { this.listeners[name] = fn; }
        emit(name, data) { if (!this.closed && this.listeners[name]) this.listeners[name]({ data }); }
        close() { this.closed = true; }
      };
    },
  });
  await drain();
  const expireUndo = async () => {
    const timers = [...undoTimers.values()];
    assert.ok(timers.length, "an undo timer is running");
    undoTimers.clear();
    timers.forEach((fire) => fire());
    await drain();
  };
  return { window: dom.window, doc: dom.window.document, sources, sockets, canvasCalls, expireUndo, undoTimers, media };
}

export function undoBar(doc) {
  const bar = doc.querySelector(".va-undo");
  return bar && !bar.hidden ? bar : null;
}

export async function setHash(window, hash) {
  window.location.hash = hash;
  await drain();
}

// The library's list items in order: each row's id, or "Undo bar" for the bar standing in a row's place.
export function libraryOrder(doc) {
  return [...doc.querySelectorAll("#studio-library .va-rows > *")]
    .filter((node) => !node.matches(".va-undo-slot") || undoBar(doc))
    .map((node) => node.getAttribute("data-session-id") ?? node.getAttribute("data-errored-id") ?? (node.matches(".va-undo-slot") ? "Undo bar" : "?"));
}

export function libRow(doc, id) {
  return doc.querySelector(`#studio-library .va-row[data-session-id="${id}"]`);
}
// The delete prompt (Confirm delete) now open, or null.
export function deletePrompt(doc) {
  return [...doc.querySelectorAll('[role="dialog"].va-confirm')].find((d) => /^Delete /.test(d.getAttribute("aria-label"))) ?? null;
}
// Presses the open delete prompt's Delete (or Cancel).
export function answerDeletePrompt(doc, label = "Delete") {
  const prompt = deletePrompt(doc);
  assert.ok(prompt, "the delete prompt is open");
  const choice = [...prompt.querySelectorAll(".va-confirm__actions button")].find((b) => b.textContent === label);
  assert.ok(choice, `the delete prompt offers ${label}`);
  choice.click();
}
// Presses a row's trash, which opens the delete prompt.
export function pressTrash(doc, row) {
  const trash = row.querySelector(".va-row__delete");
  assert.ok(trash, "the row has its trash");
  trash.click();
}
// Deletes a session row: its trash, then the prompt's Delete.
export function deleteRow(doc, id) {
  pressTrash(doc, libRow(doc, id));
  answerDeletePrompt(doc);
}
export function erroredRow(doc, id) {
  return doc.querySelector(`#studio-library .va-row[data-errored-id="${id}"]`);
}
// The session the reading page shows: [] on the library page, during compare, or when
// no reading is loaded. The fixture's filename is `<id>.wav`.
export function openSessions(doc) {
  if (doc.getElementById("dashboard").dataset.studioPage !== "report") return [];
  if (doc.getElementById("studio-compare")) return [];
  if (doc.getElementById("main-content").classList.contains("hidden")) return [];
  return [doc.getElementById("reading-name").textContent.replace(/\.wav$/, "")];
}
export function libraryPage(doc) {
  return doc.getElementById("dashboard").dataset.studioPage === "library";
}

export function hidden(element) {
  for (let node = element; node && node.nodeType === 1; node = node.parentElement) {
    if (node.hidden || node.classList.contains("hidden") || node.style.display === "none") return true;
  }
  return false;
}

export function chooseFile(window, input, name) {
  const file = new window.File(["RIFF"], name, { type: "audio/wav" });
  Object.defineProperty(input, "files", { value: [file], configurable: true });
  input.dispatchEvent(new window.Event("change", { bubbles: true }));
}

// The notices at the top of the Studio column, each as [kind, title, caption, action labels].
export function notices(doc) {
  return [...doc.getElementById("studio-notices").children].map((node) => [
    [...node.classList].find((c) => c.startsWith("va-notice--"))?.slice("va-notice--".length) ?? node.className,
    node.querySelector(".va-notice__title")?.textContent ?? null,
    node.querySelector(".va-notice__caption")?.textContent ?? null,
    [...node.querySelectorAll("button")].map((b) => b.textContent),
  ]);
}
export function showsError(doc) {
  return notices(doc).some((n) => n[0] === "error");
}

export const TWO = { items: [summary("s1", "2026-06-02T10:00:00Z"), summary("s2", "2026-06-01T10:00:00Z")] };

// Runs the named case from `cases` and prints "OK", or prints the failure and
// exits non-zero. Each entry script passes its own CASES table.
export function runCase(cases, name) {
  if (!cases[name]) {
    process.stderr.write(`usage: node <harness>.mjs <${Object.keys(cases).join("|")}>\n`);
    process.exit(2);
  }
  cases[name]()
    .then(() => {
      process.stdout.write("OK\n");
      process.exit(0);
    })
    .catch((err) => {
      process.stderr.write(`harness failed: ${err.stack || err.message}\n`);
      process.exit(1);
    });
}
