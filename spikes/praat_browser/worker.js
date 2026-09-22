const base = 'https://cdn.jsdelivr.net/pyodide/v0.26.2/full/';
const wheel = 'praat_parselmouth-0.5.0.dev0-cp312-cp312-pyodide_2024_0_wasm32.whl';
(async () => {
 try {
  postMessage({status: 'Loading Pyodide'});
  importScripts(`${base}pyodide.js`);
  const pyodide = await loadPyodide({indexURL: base});
  await pyodide.loadPackage('numpy');
  postMessage({status: 'Loading experimental Parselmouth wheel'});
  const get = async (url) => {
   const response = await fetch(url);
   if (!response.ok) throw new Error(`${url}: HTTP ${response.status}`);
   return new Uint8Array(await response.arrayBuffer());
  };
  pyodide.unpackArchive(await get(wheel), 'zip', {extractDir: '/home/pyodide'});
  pyodide.unpackArchive(await get('source.zip'), 'zip', {extractDir: '/home/pyodide'});
  const manifest = await get('fixtures.json');
  const fixtures = JSON.parse(new TextDecoder().decode(manifest));
  pyodide.FS.writeFile('/home/pyodide/fixtures.json', manifest);
  for (const name of [...fixtures, 'report.py', 'suite.py']) {
   pyodide.FS.writeFile(`/home/pyodide/${name}`, await get(name));
  }
  postMessage({status: 'Analyzing fixtures through production engine'});
  const result = await pyodide.runPythonAsync(`
import json
from suite import run_suite
json.dumps(run_suite('/home/pyodide'), allow_nan=False)
`);
  postMessage({status: 'complete', result: JSON.parse(result)});
 } catch (error) {
  postMessage({status: 'failed', error: String(error), stack: error.stack});
 }
})();
