// jsdom harness for the analyzer dashboard DOM golden test.
//
// Usage: node render.mjs <fixture-json-path>
// Writes the normalized serialized DOM of the shell's header, #analyzer-view and the shell's
// tab bar to stdout.

import { readFileSync } from 'node:fs';

import { VirtualConsole } from 'jsdom';

import {
  bootAppShell,
  exitOnUnhandledRejection,
  holdTimeouts,
  installClock,
} from './app-shell.mjs';
import { bootBodyKey, defaultBootBodies, jsonResponse } from './boot-fetch.mjs';
import { serialize } from './serialize.mjs';

exitOnUnhandledRejection();

function makeFetchStub() {
  // Every startup fetch the application issues gets a canned body from
  // boot-fetch.mjs so the shell initializes without throwing. Anything else
  // rejects so a new boot-time fetch cannot silently land: the rejection
  // reaches stderr through the VirtualConsole and the pytest wrapper fails.
  const bodies = defaultBootBodies();
  return async (input) => {
    const url = typeof input === 'string' ? input : input.url;
    const key = bootBodyKey(url);
    if (key) return jsonResponse(bodies[key]);
    throw new Error(
      `harness fetch stub has no route for ${url}. ` +
        'If this is an intentional new boot-time call, add a route and a ' +
        'default body in boot-fetch.mjs.'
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
  const virtualConsole = new VirtualConsole();
  // Forward every error-class signal from the page to the harness's
  // stderr. The pytest wrapper treats any stderr output as a test
  // failure, so this single channel covers:
  //   - jsdomError (thrown but uncaught script errors)
  //   - error      (console.error from page scripts)
  //   - warn       (console.warn, e.g. a boot fetch whose response
  //                  fails contract validation)
  // Without these handlers the page can call console.error/warn and
  // the test passes silently.
  virtualConsole.on('jsdomError', (err) => {
    process.stderr.write(`[jsdom] ${err.message}\n`);
  });
  virtualConsole.on('error', (...args) => {
    process.stderr.write(`[console.error] ${args.map(String).join(' ')}\n`);
  });
  virtualConsole.on('warn', (...args) => {
    process.stderr.write(`[console.warn] ${args.map(String).join(' ')}\n`);
  });

  const dom = await bootAppShell({
    virtualConsole,
    beforeParse(window) {
      // Freeze time so any Date-based formatting is deterministic.
      const FROZEN_NOW = Date.UTC(2026, 0, 1, 12, 0, 0);
      installClock(window, () => FROZEN_NOW);
      // studio.ts drops each block's `reveal` class 900 ms after a render; the
      // snapshot is of the render itself, so that timer never fires here.
      holdTimeouts(window, 900);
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

  // Drain any microtasks queued by startup fetches.
  for (let i = 0; i < 5; i += 1) {
    await new Promise((r) => setImmediate(r));
  }

  return dom;
}

async function renderFixture(dom, fixturePath) {
  const fixture = JSON.parse(readFileSync(fixturePath, 'utf8'));
  const { window } = dom;

  const render = window.vaTestModules?.renderResultPayload;
  if (typeof render !== 'function') {
    throw new Error(
      'window.vaTestModules.renderResultPayload is not exposed — check ' +
        'that tests/web_golden/app-entry.ts still re-exports it from ' +
        'web/app/studio/app.ts and that the bundle loads cleanly.'
    );
  }

  // Drive the actual production render path twice. The first call
  // exercises the success-path flow (visibility flips, studio.render,
  // timeline.setData, transcript.setData) end-to-end. The second
  // call exercises the re-render contract: every renderer is
  // expected to fully replace its container's children, not append.
  // A replaceChildren → append regression doubles the rendered
  // nodes and the snapshot diverges from the committed golden.
  await render(fixture);
  await render(fixture);

  // Drain microtasks scheduled by the async render path.
  for (let i = 0; i < 3; i += 1) {
    await new Promise((r) => setImmediate(r));
  }
}

async function main() {
  const fixturePath = process.argv[2];
  if (!fixturePath) {
    process.stderr.write('usage: node render.mjs <fixture-json-path>\n');
    process.exit(2);
  }

  const dom = await buildJsdom();
  let snapshot;
  try {
    await renderFixture(dom, fixturePath);

    const doc = dom.window.document;
    const parts = [
      doc.querySelector('body > header.va-header'),
      doc.getElementById('analyzer-view'),
      doc.querySelector('body > nav.va-tabbar'),
    ];
    if (parts.some((part) => !part)) {
      throw new Error('the header, #analyzer-view or the tab bar is not in the DOM');
    }
    snapshot = parts.map(serialize).join('');
  } finally {
    // Closing the window clears application timers after the snapshot is
    // complete, so Node does not linger for a page's cold-boot fallback.
    dom.window.close();
  }
  await writeStdout(snapshot);
}

main().catch((err) => {
  process.stderr.write(`harness failed: ${err.stack || err.message}\n`);
  process.exit(1);
});
