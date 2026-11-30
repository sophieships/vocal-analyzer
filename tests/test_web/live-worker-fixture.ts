// The live worker's handler on the WebAssembly core committed in web/vocal-core, fetched and
// verified as the browser fetches it. Each call of `liveWorker` bundles a fresh copy of the
// worker, so it starts with no session and no loaded core.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { LIVE_PROTOCOL } from '../../web/app/worker/live-protocol';
import type { LiveResponse } from '../../web/app/worker/live-protocol';
import type { VocalCore } from '../../web/vocal-core/vocal-core';

export type Handler = (data: unknown, send: (message: LiveResponse) => void) => Promise<void>;
const MODULE_URL = 'https://app.test/assets/vocal_core_wasm.wasm';
export const MODULE = readFileSync('web/vocal-core/vocal_core_wasm.wasm');

/** Serves the module at MODULE_URL: these bytes, or this HTTP status. */
export const served: { bytes: Uint8Array; status: number; fetches: number } = {
  bytes: MODULE,
  status: 200,
  fetches: 0,
};
const fetchOther = globalThis.fetch;
globalThis.fetch = async (input, init) => {
  if (String(input) !== MODULE_URL) return fetchOther(input, init);
  served.fetches++;
  return new Response(served.status === 200 ? Uint8Array.from(served.bytes) : null, {
    status: served.status,
  });
};

let loads = 0;
export async function liveWorker(): Promise<{
  handle: Handler;
  call: (message: object) => Promise<LiveResponse>;
  core: () => Promise<VocalCore>;
}> {
  served.bytes = MODULE;
  served.status = 200;
  served.fetches = 0;
  const { build } = await import('esbuild');
  const bundled = await build({
    stdin: {
      contents:
        "export { handleLiveRequest } from './web/app/worker/live-worker'; export { liveCore } from './web/app/worker/live-core';",
      resolveDir: process.cwd(),
      loader: 'ts',
    },
    bundle: true,
    write: false,
    format: 'esm',
    logLevel: 'silent',
    plugins: [
      {
        name: 'module-url',
        setup(builder) {
          builder.onResolve({ filter: /\.wasm\?url$/ }, () => ({
            path: 'module-url',
            namespace: 'test',
          }));
          builder.onLoad({ filter: /.*/, namespace: 'test' }, () => ({
            contents: `export default ${JSON.stringify(MODULE_URL)};`,
          }));
        },
      },
    ],
  });
  // A distinct URL gives each test a fresh module, and with it no session and no core.
  const source = `${bundled.outputFiles[0].text}\n// load ${loads++}`;
  const worker = (await import(`data:text/javascript,${encodeURIComponent(source)}`)) as {
    handleLiveRequest: Handler;
    liveCore: () => Promise<VocalCore>;
  };
  return {
    handle: worker.handleLiveRequest,
    core: worker.liveCore,
    call: async (message) => {
      const replies: LiveResponse[] = [];
      await worker.handleLiveRequest(
        { kind: 'live', version: LIVE_PROTOCOL, ...message },
        (reply) => replies.push(reply)
      );
      assert.equal(replies.length, 1);
      return replies[0];
    },
  };
}
