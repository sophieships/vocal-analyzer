(async () => {
  try {
    const started = performance.now();
    const { env } = await import('./ort.wasm.min.mjs');
    const base = new URL('runtime/pyodide/', self.location.href).href;
    const { loadPyodide } = await import(`${base}pyodide.mjs`);
    const py = await loadPyodide({ indexURL: base });
    await py.loadPackage('numpy');
    const get = async (name) => {
      const response = await fetch(name);
      if (!response.ok) throw new Error(`${name}: HTTP ${response.status}`);
      return new Uint8Array(await response.arrayBuffer());
    };
    const runtime = JSON.parse(new TextDecoder().decode(await get('runtime/manifest.json')));
    py.unpackArchive(await get(`runtime/${runtime.parselmouth.path}`), 'zip', {
      extractDir: '/home/pyodide',
    });
    py.unpackArchive(await get('source.zip'), 'zip', { extractDir: '/home/pyodide' });
    py.FS.writeFile('/home/pyodide/features.py', await get('features.py'));
    const fixtures = JSON.parse(new TextDecoder().decode(await get('fixtures.json')));
    const results = {};
    for (const name of fixtures) {
      py.FS.writeFile(`/home/pyodide/${name}`, await get(name));
      py.globals.set('fixture_path', `/home/pyodide/${name}`);
      const result = JSON.parse(
        await py.runPythonAsync(
          'import json\nfrom features import probe_features\njson.dumps(probe_features(fixture_path))'
        )
      );
      const begin = performance.now();
      const model = await get('voxceleb_resnet34_LM.onnx');
      const wasm = await get('ort-wasm-simd-threaded.wasm');
      const module = await get('ort-wasm-simd-threaded.mjs');
      const features = Float32Array.from(result.features);
      const speakerWorker = new Worker('speaker.worker.mjs', { type: 'module' });
      try {
        const response = await new Promise((resolve, reject) => {
          speakerWorker.onmessage = ({ data }) =>
            data.type === 'complete' ? resolve(data) : reject(new Error(data.message));
          speakerWorker.onerror = (event) => reject(new Error(event.message));
          speakerWorker.postMessage({ model, wasm, module, features, frames: result.shape[1] }, [
            model.buffer,
            wasm.buffer,
            module.buffer,
            features.buffer,
          ]);
        });
        result.embedding = response.embedding.embedding;
      } finally {
        speakerWorker.terminate();
      }
      result.inference_ms = performance.now() - begin;
      results[name] = result;
      py.FS.unlink(`/home/pyodide/${name}`);
    }
    postMessage({
      status: 'complete',
      result: {
        fixtures: results,
        onnxruntime: env.versions.web,
        elapsed_ms: performance.now() - started,
        provider: 'wasm',
        threads: 1,
        runtime: runtime.versions,
      },
    });
  } catch (error) {
    postMessage({ status: 'failed', error: String(error), stack: error.stack });
  }
})();
