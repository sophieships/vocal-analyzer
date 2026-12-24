// Vite turns `?worker&url` imports into an asset URL, but tsx would load and execute the
// worker entrypoint itself. Resolve them, from import and require() alike, to a module that
// exports a fixture URL, as module-entry.mjs does for esbuild bundles.
import { registerHooks } from 'node:module';

const fixture = new URL('./worker-url-fixture.mjs', import.meta.url).href;

registerHooks({
  resolve(specifier, context, nextResolve) {
    if (specifier.endsWith('?worker&url')) return nextResolve(fixture, context);
    return nextResolve(specifier, context);
  },
});
