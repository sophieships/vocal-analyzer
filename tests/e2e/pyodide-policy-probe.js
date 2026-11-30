// Copied into the Pyodide and speaker worker directories of the test release. Run as a worker or
// as a page module, it reports what the Content-Security-Policy there allows of the steps that
// web/app/worker/runtime.ts and the Pyodide loader take.
function evaluates() {
  try {
    return new Function('return true')();
  } catch (error) {
    if (error instanceof EvalError) return false;
    throw error;
  }
}

async function probe() {
  const source = 'export default new Function("return true")();';
  const blobModule = await import(
    URL.createObjectURL(new Blob([source], { type: 'text/javascript' }))
  ).then(
    (module) => (module.default ? 'evaluates' : 'refuses eval'),
    (error) => `refused: ${error.name}`
  );
  const webAssembly = await WebAssembly.compile(new Uint8Array([0, 97, 115, 109, 1, 0, 0, 0])).then(
    () => true,
    () => false
  );
  return { eval: evaluates(), blobModule, webAssembly };
}

if (typeof WorkerGlobalScope !== 'undefined') probe().then((result) => postMessage(result));
else globalThis.pyodidePolicyProbe = probe();
