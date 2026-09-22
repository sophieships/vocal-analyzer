(async () => {
 try {
  const started = performance.now();
  const base = new URL('runtime/pyodide/', self.location.href).href;
  importScripts(`${base}pyodide.js`);
  const py = await loadPyodide({indexURL: base});
  await py.loadPackage('numpy');
  const get = async name => {
   const response = await fetch(name);
   if (!response.ok) throw new Error(`${name}: HTTP ${response.status}`);
   return new Uint8Array(await response.arrayBuffer());
  };
  const runtime = JSON.parse(new TextDecoder().decode(await get('runtime/manifest.json')));
  py.unpackArchive(await get(`runtime/${runtime.parselmouth.path}`), 'zip', {extractDir:'/home/pyodide'});
  py.unpackArchive(await get('source.zip'), 'zip', {extractDir:'/home/pyodide'});
  py.FS.writeFile('/home/pyodide/features.py', await get('features.py'));
  const fixtures = JSON.parse(new TextDecoder().decode(await get('fixtures.json')));
  const ort = await import('./ort.wasm.min.mjs');
  ort.env.wasm.numThreads = 1;
  ort.env.wasm.proxy = false;
  const session = await ort.InferenceSession.create(await get('voxceleb_resnet34_LM.onnx'), {executionProviders:['wasm']});
  const results = {};
  for (const name of fixtures) {
   py.FS.writeFile(`/home/pyodide/${name}`, await get(name));
   py.globals.set('fixture_path', `/home/pyodide/${name}`);
   const result = JSON.parse(await py.runPythonAsync('import json\nfrom features import probe_features\njson.dumps(probe_features(fixture_path))'));
   const begin = performance.now();
   const outputs = await session.run({[session.inputNames[0]]:new ort.Tensor('float32', Float32Array.from(result.features), result.shape)});
   const values = outputs[session.outputNames[0]].data;
   const norm = Math.sqrt(Array.from(values).reduce((sum, x) => sum + x*x, 0));
   result.embedding = Array.from(values, x => Math.fround(x/norm));
   result.inference_ms = performance.now() - begin;
   results[name] = result;
   py.FS.unlink(`/home/pyodide/${name}`);
  }
  await session.release();
  postMessage({status:'complete',result:{fixtures:results,onnxruntime:ort.env.versions.web,elapsed_ms:performance.now()-started,provider:'wasm',threads:1,runtime:runtime.versions}});
 } catch(error) {postMessage({status:'failed',error:String(error),stack:error.stack});}
})();
