// Boots the real application shell (index.html plus the bundled app entry) in
// jsdom for the full-shell harnesses: render.mjs, surface_render.mjs,
// practice_watcher.mjs, practice_flow.mjs and studio_app.mjs. Each harness
// supplies its own fetch stub, console handling and extra window stubs through
// `beforeParse`; everything they share lives here.

import { createHash } from 'node:crypto';
import { IDBFactory, IDBKeyRange } from 'fake-indexeddb';

import { JSDOM, requestInterceptor } from 'jsdom';

import { installFetchClasses } from './boot-fetch.mjs';
import installDialogStub from './dialog-stub.cjs';
import { appHtml, appScript } from './module-entry.mjs';

// An http origin: the routes module rewrites a legacy or empty hash with history.replaceState,
// which jsdom refuses on a file: URL.
const INDEX_HTML_URL = 'http://localhost/index.html';

// A rejection nobody handles (for example a fetch chain that settles after the
// harness wrote its output) fails the harness instead of passing silently.
export function exitOnUnhandledRejection() {
  process.on('unhandledRejection', (reason) => {
    const message = reason instanceof Error ? reason.stack || reason.message : String(reason);
    process.stderr.write(`unhandled rejection: ${message}\n`);
    process.exit(1);
  });
}

// Replace window.Date so `new Date()` and Date.now() read `now()`.
export function installClock(window, now) {
  const RealDate = window.Date;
  window.Date = class ClockDate extends RealDate {
    constructor(...args) {
      if (args.length === 0) super(now());
      else super(...args);
    }
    static now() {
      return now();
    }
  };
}

// Hold every window.setTimeout of exactly `delay` ms instead of running it, so the
// harness decides when it fires however slowly the host runs. Returns the held
// callbacks by handle; clearTimeout on a held handle drops it.
export function holdTimeouts(window, delay) {
  const held = new Map();
  const realSetTimeout = window.setTimeout.bind(window);
  const realClearTimeout = window.clearTimeout.bind(window);
  let next = 0;
  window.setTimeout = (callback, ms, ...args) => {
    if (ms !== delay) return realSetTimeout(callback, ms, ...args);
    next -= 1;
    held.set(next, () => callback(...args));
    return next;
  };
  window.clearTimeout = (handle) => {
    if (!held.delete(handle)) realClearTimeout(handle);
  };
  return held;
}

// Stubs every harness needs before the app runs: Node's fetch classes, a
// canvas context whose methods do nothing (jsdom returns null), and
// requestAnimationFrame run as a microtask so paints happen in a fixed order.
function installShellStubs(window) {
  installFetchClasses(window);
  installDialogStub(window);
  window.indexedDB = new IDBFactory();
  window.IDBKeyRange = IDBKeyRange;
  window.TextEncoder = TextEncoder;
  window.structuredClone = structuredClone;
  window.Blob = Blob;
  Object.defineProperty(window.crypto, 'subtle', {
    value: {
      async digest(algorithm, data) {
        return Uint8Array.from(createHash(algorithm).update(data).digest()).buffer;
      },
    },
  });
  window.HTMLCanvasElement.prototype.getContext = function () {
    return new Proxy(
      {},
      {
        get(_target, name) {
          return name === 'measureText'
            ? (text) => ({ width: String(text).length * 5.4 })
            : () => undefined;
        },
      }
    );
  };
  window.requestAnimationFrame = (cb) => {
    window.queueMicrotask(() => cb(window.performance.now()));
    return 0;
  };
  window.cancelAnimationFrame = () => {};
  // jsdom has no layout and does not implement scrolling the window.
  window.scrollTo = () => {};
}

// Build the shell and resolve once the window's load event has fired, so every
// script in index.html has run. `beforeParse(window)` runs after the shared
// stubs and may replace any of them. `url` defaults to index.html on a local http origin.
export async function bootAppShell({ virtualConsole, beforeParse, url = INDEX_HTML_URL }) {
  let blockedResource;
  const dom = new JSDOM(appHtml(), {
    url,
    runScripts: 'dangerously',
    resources: {
      interceptors: [
        requestInterceptor(async ({ url }) => {
          const entry = appScript(url);
          if (entry) {
            return new Response(await entry, {
              headers: { 'Content-Type': 'application/javascript' },
            });
          }
          // jsdom has no layout, so stylesheets get empty bodies.
          if (url.endsWith('.css')) {
            return new Response('', { headers: { 'Content-Type': 'text/css' } });
          }
          if (url.startsWith('http://') || url.startsWith('https://')) {
            const error = new Error(`harness blocked unknown resource: ${url}`);
            blockedResource ??= error;
            throw error;
          }
        }),
      ],
    },
    pretendToBeVisual: true,
    virtualConsole,
    beforeParse(window) {
      installShellStubs(window);
      if (beforeParse) beforeParse(window);
    },
  });
  await new Promise((resolveLoad) => {
    if (dom.window.document.readyState === 'complete') resolveLoad();
    else dom.window.addEventListener('load', () => resolveLoad(), { once: true });
  });
  // jsdom reports failed resource loads through the virtual console and still fires load.
  if (blockedResource) {
    dom.window.close();
    throw blockedResource;
  }
  return dom;
}
