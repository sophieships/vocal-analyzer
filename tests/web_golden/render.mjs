import { appHtml, appScript } from "./module-entry.mjs";
// jsdom harness for the analyzer dashboard DOM golden test.
//
// Usage: node render.mjs <fixture-json-path>
// Writes the normalized serialized DOM of #analyzer-view to stdout.

import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

import { JSDOM, ResourceLoader, VirtualConsole } from "jsdom";

import { serialize } from "./serialize.mjs";

// Any straggling rejection (e.g. a fetch chain queued after serialize()
// has already written stdout) must still fail the harness loudly.
process.on("unhandledRejection", (reason) => {
  const message = reason instanceof Error ? reason.stack || reason.message : String(reason);
  process.stderr.write(`unhandled rejection: ${message}\n`);
  process.exit(1);
});

const HERE = dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = resolve(HERE, "..", "..");
const STATIC_DIR = resolve(REPO_ROOT, "src/vocal_analyzer/web/static");
const INDEX_HTML_PATH = resolve(STATIC_DIR, "index.html");

// External URLs the harness stubs with an empty body. Each entry is
// matched against the requested URL with String.prototype.includes.
// Anything not in this list rejects from the resource loader so a new
// CDN dependency cannot be silently swallowed. The app currently has
// zero CDN dependencies (Chart.js is vendored), so the list is empty.
const STUBBED_EXTERNAL_URLS = [];

// Local scripts stubbed with an empty body: the vendored Chart.js bundle
// would otherwise execute for real and overwrite the deterministic
// window.Chart stub installed in beforeParse. Matched with endsWith.
const STUBBED_LOCAL_SCRIPTS = ["vendor/chart.umd.js"];

class HarnessResourceLoader extends ResourceLoader {
  fetch(url, options) {
    const entry = appScript(url);
    if (entry) return Promise.resolve(entry);
    if (url.startsWith("http://") || url.startsWith("https://")) {
      const stubbed = STUBBED_EXTERNAL_URLS.some((needle) => url.includes(needle));
      if (!stubbed) {
        return Promise.reject(
          new Error(
            `harness blocked unknown external URL: ${url}. ` +
              "If this is an intentional new dependency, add it to " +
              "STUBBED_EXTERNAL_URLS in render.mjs and decide how it " +
              "should be stubbed.",
          ),
        );
      }
      // Recognized URL: return an empty body.
      return Promise.resolve(Buffer.from(""));
    }
    if (STUBBED_LOCAL_SCRIPTS.some((needle) => url.endsWith(needle))) {
      return Promise.resolve(Buffer.from(""));
    }
    // Stylesheets don't affect the DOM-structure golden, and the production
    // Tailwind bundle uses modern CSS (@layer / color-mix / @property) that
    // jsdom's CSS parser rejects with "Could not parse CSS stylesheet". Return
    // an empty body so no stylesheet is parsed.
    if (url.endsWith(".css")) {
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
    // Real /sessions shape (enriched): items + target bands for Home.
    [
      /\/api\/v1\/sessions/,
      {
        items: [],
        next_cursor: null,
        targets: {
          pitch: { low: 165, high: 255 },
          resonance: { low: 1175, high: 1300 },
        },
      },
    ],
    [/\/api\/v1\/references/, { references: [] }],
    [/\/api\/v1\/practice-records/, { items: [] }],
    // Boot-time preferences load (prefs.js) — minimal valid prefs document so
    // the warm-cache boot resolves without a console.warn (which fails the test).
    [
      /\/api\/v1\/preferences/,
      {
        schema_version: 1,
        target_overrides: {},
        layout: {},
        display: { resonance_unit: "dispersion_hz", default_timeline_zoom: "phrase" },
      },
    ],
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

function writeStdout(payload) {
  return new Promise((resolveWrite, rejectWrite) => {
    process.stdout.write(payload, (error) => {
      if (error) rejectWrite(error);
      else resolveWrite();
    });
  });
}

async function buildJsdom() {
  const html = appHtml();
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

  if (typeof window._renderResultPayload !== "function") {
    throw new Error(
      "window._renderResultPayload is not exposed — the test hook at " +
        "the end of app.js' IIFE failed to attach. Check that the " +
        "hook still reads `window._renderResultPayload = " +
        "renderResultPayload;` and that app.js loads cleanly.",
    );
  }

  // Drive the actual production render path twice. The first call
  // exercises the success-path flow (visibility flips, buildSummary,
  // timeline.setData, transcript.setData) end-to-end. The second
  // call exercises the re-render contract: every renderer is
  // expected to fully replace its container's children, not append.
  // A replaceChildren → append regression doubles the rendered
  // nodes and the snapshot diverges from the committed golden.
  await window._renderResultPayload(fixture);
  await window._renderResultPayload(fixture);

  // Drain microtasks scheduled by the async render path.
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
  let snapshot;
  try {
    await renderFixture(dom, fixturePath);

    const root = dom.window.document.getElementById("analyzer-view");
    if (!root) {
      throw new Error("#analyzer-view not found in DOM");
    }
    snapshot = serialize(root);
  } finally {
    // Closing the window clears application timers after the snapshot is
    // complete, so Node does not linger for Home's cold-boot fallback.
    dom.window.close();
  }
  await writeStdout(snapshot);
}

main().catch((err) => {
  process.stderr.write(`harness failed: ${err.stack || err.message}\n`);
  process.exit(1);
});
