self.onmessage = async ({ data: inputs }) => {
  const started = performance.now();
  const observations = [];
  let pyodide;
  function observe(stage) {
    observations.push({
      stage,
      elapsed_ms: performance.now() - started,
      wasm_linear_memory_capacity_bytes: pyodide?._module?.HEAP8?.buffer.byteLength ?? null,
      js_heap_used_bytes: performance.memory?.usedJSHeapSize ?? null,
    });
    postMessage({ status: stage });
  }
  async function get(url) {
    const response = await fetch(url);
    if (!response.ok) throw new Error(`${url}: HTTP ${response.status}`);
    return new Uint8Array(await response.arrayBuffer());
  }
  try {
    const manifestURL = new URL('runtime/manifest.json', self.location.href);
    const manifest = JSON.parse(new TextDecoder().decode(await get(manifestURL)));
    if (manifest.schema_version !== 1) throw new Error('Unsupported runtime manifest version');
    const base = new URL(manifest.pyodide.index_url, manifestURL).href;
    observe('Loading pinned Pyodide');
    const { loadPyodide } = await import(`${base}pyodide.mjs`);
    pyodide = await loadPyodide({ indexURL: base });
    observe('Loading pinned NumPy');
    await pyodide.loadPackage('numpy');
    async function unpack(artifact) {
      let bytes = await get(new URL(artifact.path, manifestURL));
      const digest = Array.from(
        new Uint8Array(await crypto.subtle.digest('SHA-256', bytes)),
        (byte) => byte.toString(16).padStart(2, '0')
      ).join('');
      if (digest !== artifact.sha256 || bytes.byteLength !== artifact.size_bytes) {
        throw new Error(`Runtime checksum mismatch: ${artifact.path}`);
      }
      pyodide.unpackArchive(bytes, 'zip', { extractDir: '/home/pyodide' });
      bytes = null;
    }
    observe('Loading source-built Parselmouth');
    await unpack(manifest.parselmouth);
    observe('Loading application package');
    await unpack(manifest.application);
    const { loadVocalCore } = await import('./vocal-core.js');
    const core = await loadVocalCore(await WebAssembly.compile(await get('vocal_core_wasm.wasm')));
    pyodide.globals.set('_presentation_json', core.presentationJson);
    pyodide.globals.set('_saved_core', core);
    pyodide.globals.set('_goal_profile_json', core.goalProfileJson);
    const versions = JSON.parse(
      await pyodide.runPythonAsync(`
import json, platform, numpy, parselmouth
json.dumps(dict(python=platform.python_version(), numpy=numpy.__version__,
                parselmouth=parselmouth.__version__, praat=parselmouth.PRAAT_VERSION))
`)
    );
    for (const [name, value] of Object.entries(versions)) {
      if (manifest.versions[name] !== value) throw new Error(`Runtime version mismatch: ${name}`);
    }
    observe('Runtime initialized');
    const fixtureBytes = await get('fixtures.json');
    pyodide.FS.writeFile('/home/pyodide/fixtures.json', fixtureBytes);
    const { decodeAudio } = await import('./audio-decode.js');
    const decoded = new Map();
    for (const [name, input] of inputs) {
      const length = input instanceof Blob ? input.size : input.samples.byteLength;
      decoded.set(name, await decodeAudio(input, name, length, async () => core));
    }
    pyodide.globals.set('browser_audio', (name) => decoded.get(name));
    const harnessFiles = [
      'cmu-slt-a0001.wav',
      'report.py',
      'suite.py',
      'operations.py',
      'harness.json',
      'request-defaults.json',
    ];
    for (const name of harnessFiles) {
      pyodide.FS.writeFile(`/home/pyodide/${name}`, await get(name));
    }
    observe('Analyzing fixtures through the production entry point');
    pyodide.globals.set('report_progress', (name) => observe(`Analyzing ${name}`));
    const result = await pyodide.runPythonAsync(`
from suite import run_suite
json.dumps(run_suite('/home/pyodide', progress=report_progress), allow_nan=False)
`);
    observe('Checking binding operations');
    const operations = JSON.parse(
      await pyodide.runPythonAsync(`
from operations import run_operations
json.dumps(run_operations('/home/pyodide/cmu-slt-a0001.wav'), allow_nan=False)
`)
    );
    if (Object.values(operations).some((operation) => operation.status !== 'passed')) {
      postMessage({
        status: 'failed',
        error: 'Binding operation failed',
        operations,
        observations,
      });
      return;
    }
    observe('Analysis complete');
    postMessage({
      status: 'complete',
      result: JSON.parse(result),
      operations,
      observations,
      runtime: {
        id: manifest.runtime_id,
        versions,
        source_revision: manifest.application.source_revision,
      },
    });
  } catch (error) {
    postMessage({ status: 'failed', error: String(error), stack: error.stack, observations });
  } finally {
    pyodide?.globals.delete('_saved_core');
    pyodide?.globals.delete('_goal_profile_json');
    pyodide?.globals.delete('_presentation_json');
  }
};
