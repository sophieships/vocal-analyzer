// Node resolve hook: Vite turns `?worker&url` imports into an asset URL, but
// tsx would load and execute the worker entrypoint itself. Resolve them to a
// fixture URL, as module-entry.mjs does for esbuild bundles.
export async function resolve(specifier, context, nextResolve) {
  if (specifier.endsWith("?worker&url")) {
    return {
      url: 'data:text/javascript,export default "/__fixture-worker.js";',
      shortCircuit: true,
    };
  }
  return nextResolve(specifier, context);
}
