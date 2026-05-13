// jsdom harness for the analyzer dashboard DOM golden test.
//
// Loads src/vocal_analyzer/web/static/index.html into jsdom, neutralizes
// dependencies that don't render in a no-canvas/no-network environment
// (Chart.js CDN, canvas 2d context, startup fetches), runs the app's
// scripts, then drives the success-path render by calling
// window.buildSummary with a canned API payload and replicating the
// visibility flips that renderResultPayload performs.
//
// Usage:
//   node render.mjs <fixture-json-path>
//
// Writes the normalized serialized DOM of #analyzer-view to stdout.

import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

import { JSDOM, ResourceLoader, VirtualConsole } from "jsdom";

import { serialize } from "./serialize.mjs";

const HERE = dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = resolve(HERE, "..", "..");
const STATIC_DIR = resolve(REPO_ROOT, "src/vocal_analyzer/web/static");
const INDEX_HTML_PATH = resolve(STATIC_DIR, "index.html");

// External URLs the harness deliberately blocks. Each entry is matched
// against the requested URL with String.prototype.includes. Anything not
// in this list raises an error from the resource loader so a new CDN
// dependency cannot be silently swallowed.
const BLOCKED_EXTERNAL_URLS = [
  "cdn.jsdelivr.net/npm/chart.js",
];

class HarnessResourceLoader extends ResourceLoader {
  fetch(url, options) {
    if (url.startsWith("http://") || url.startsWith("https://")) {
      const allowed = BLOCKED_EXTERNAL_URLS.some((needle) => url.includes(needle));
      if (!allowed) {
        return Promise.reject(
          new Error(
            `harness blocked unknown external URL: ${url}. ` +
              "If this is an intentional new dependency, add it to " +
              "BLOCKED_EXTERNAL_URLS in render.mjs and decide how it " +
              "should be stubbed.",
          ),
        );
      }
      // Recognized blocked URL: return an empty body. window.Chart is
      // stubbed in beforeParse, so an empty script body is fine.
      return Promise.resolve(Buffer.from(""));
    }
    return super.fetch(url, options);
  }
}

function makeFetchStub() {
  // Map of URL substring -> JSON body to return. Every startup fetch
  // app.js issues against the API gets a benign canned response so the
  // app initializes without throwing.
  //
  // Anything else throws via Promise.reject so a new boot-time fetch
  // cannot silently land. The promise rejection turns into an
  // unhandledRejection inside jsdom which surfaces on stderr through
  // the VirtualConsole, and the pytest wrapper fails the test.
  const routes = [
    [/\/api\/v1\/config/, { models: [], default_model: "" }],
    [/\/api\/v1\/docs-links/, {}],
    [/\/api\/v1\/sessions/, []],
    [/\/api\/v1\/references/, { references: [] }],
  ];

  return async (input) => {
    const url = typeof input === "string" ? input : input.url;
    for (const [pattern, body] of routes) {
      if (pattern.test(url)) {
        return new Response(JSON.stringify(body), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        });
      }
    }
    throw new Error(
      `harness fetch stub has no route for ${url}. ` +
        "If this is an intentional new boot-time call, add a route in " +
        "makeFetchStub() with the canned response shape the dashboard " +
        "needs to render the golden state.",
    );
  };
}

async function buildJsdom() {
  const html = readFileSync(INDEX_HTML_PATH, "utf8");
  const virtualConsole = new VirtualConsole();
  // Forward every error-class signal from the page to the harness's
  // stderr. The pytest wrapper treats any stderr output as a test
  // failure, so this single channel covers:
  //   - jsdomError (thrown but uncaught script errors)
  //   - error      (console.error from page scripts, e.g. the
  //                  injectSvg fallback path in summary.js)
  //   - warn       (console.warn, e.g. the /api/v1/docs-links boot
  //                  failure path in summary.js)
  // Without these handlers the page can call console.error/warn and
  // the test passes silently.
  virtualConsole.on("jsdomError", (err) => {
    process.stderr.write(`[jsdom] ${err.message}\n`);
  });
  virtualConsole.on("error", (...args) => {
    process.stderr.write(`[console.error] ${args.map(String).join(" ")}\n`);
  });
  virtualConsole.on("warn", (...args) => {
    process.stderr.write(`[console.warn] ${args.map(String).join(" ")}\n`);
  });

  const dom = new JSDOM(html, {
    url: pathToFileURL(INDEX_HTML_PATH).href,
    runScripts: "dangerously",
    resources: new HarnessResourceLoader(),
    pretendToBeVisual: true,
    virtualConsole,
    beforeParse(window) {
      // Freeze time so any Date-based formatting is deterministic.
      const FROZEN_NOW = Date.UTC(2026, 0, 1, 12, 0, 0);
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

      // Chart.js stub. The dashboard treats it as a constructor that
      // accepts (ctx, config) and exposes update()/destroy(); the stub
      // matches that surface without drawing anything.
      window.Chart = class ChartStub {
        constructor() {}
        update() {}
        destroy() {}
        resize() {}
      };
      window.Chart.register = () => {};
      window.Chart.defaults = { font: {}, color: "" };

      // jsdom's HTMLCanvasElement.getContext returns null. The timeline
      // and vowel charts call ctx.setTransform / ctx.fillRect during
      // setup; a Proxy of no-op functions keeps construction non-fatal.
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

      // requestAnimationFrame -> microtask. renderResultPayload awaits
      // one rAF before drawing; in jsdom rAF can be flaky, so route
      // through queueMicrotask for determinism.
      window.requestAnimationFrame = (cb) => {
        window.queueMicrotask(() => cb(window.performance.now()));
        return 0;
      };
      window.cancelAnimationFrame = () => {};

      // Stub fetch BEFORE app scripts run so the boot-time
      // /api/v1/docs-links and /api/v1/config calls resolve without
      // hitting the network.
      window.fetch = makeFetchStub();

      // EventSource is used by the upload flow; the harness never
      // triggers an upload, but keep a no-op stub so accidental wiring
      // does not crash.
      window.EventSource = class {
        constructor() {}
        addEventListener() {}
        close() {}
      };
    },
  });

  // Wait for the window 'load' event so every <script src=> referenced
  // by index.html has finished executing.
  await new Promise((resolve) => {
    if (dom.window.document.readyState === "complete") {
      resolve();
    } else {
      dom.window.addEventListener("load", () => resolve(), { once: true });
    }
  });

  // Drain any microtasks queued by startup fetches.
  for (let i = 0; i < 5; i += 1) {
    await new Promise((r) => setImmediate(r));
  }

  return dom;
}

async function renderFixture(dom, fixturePath) {
  const fixture = JSON.parse(readFileSync(fixturePath, "utf8"));
  const { window } = dom;

  if (typeof window.buildSummary !== "function") {
    throw new Error(
      "window.buildSummary is not exposed — summary.js failed to load. " +
        "Check that index.html still includes summary.js before app.js.",
    );
  }

  // Render twice with the same fixture to exercise the re-render
  // contract. Every summary renderer is expected to fully replace its
  // container's children, not append; if a contributor regresses
  // replaceChildren → append the second call doubles the rendered
  // nodes and the snapshot diverges from the committed golden. Done
  // here in the harness so the assertion lives in the golden itself.
  window.buildSummary(fixture);
  window.buildSummary(fixture);

  // Replicate the four visibility flips renderResultPayload performs
  // on the success path (see app.js:613-616). The exact form matters:
  // empty-state is hidden via inline `style.display = 'none'`, NOT the
  // `hidden` HTML attribute, because that is what production does.
  // test_dom_golden_contract.py pins these literal lines so a future
  // edit that flips `remove` to `add` or changes the empty-state
  // mechanism is caught by a static check, not just by the snapshot.
  const doc = window.document;
  const playerBar = doc.getElementById("player-bar");
  const timelineContainer = doc.getElementById("timeline-container");
  const mainContent = doc.getElementById("main-content");
  const emptyState = doc.getElementById("empty-state");
  if (playerBar) playerBar.classList.remove("hidden");
  if (timelineContainer) timelineContainer.classList.remove("hidden");
  if (mainContent) mainContent.classList.remove("hidden");
  if (emptyState) emptyState.style.display = "none";

  // Drain microtasks scheduled by buildSummary (it does not await, but
  // its child renderers may queue work).
  for (let i = 0; i < 3; i += 1) {
    await new Promise((r) => setImmediate(r));
  }
}

async function main() {
  const fixturePath = process.argv[2];
  if (!fixturePath) {
    process.stderr.write("usage: node render.mjs <fixture-json-path>\n");
    process.exit(2);
  }

  const dom = await buildJsdom();
  await renderFixture(dom, fixturePath);

  const root = dom.window.document.getElementById("analyzer-view");
  if (!root) {
    process.stderr.write("error: #analyzer-view not found in DOM\n");
    process.exit(3);
  }

  const snapshot = serialize(root);
  process.stdout.write(snapshot);
}

main().catch((err) => {
  process.stderr.write(`harness failed: ${err.stack || err.message}\n`);
  process.exit(1);
});
