import { ApplicationError } from '../application/contracts';
import { mappedError } from './errors';
import { parseRuntimeManifest, fetchVerifiedAsset } from '../packages/manifest';
import type { Asset } from '../packages/manifest';

/** A JavaScript reference to a Python object. Python keeps the object alive until `destroy`. */
export interface PyProxy {
  (...args: unknown[]): unknown;
  get(key: unknown): unknown;
  destroy(): void;
}
export interface Pyodide {
  FS: { writeFile(path: string, bytes: Uint8Array): void; unlink(path: string): void; mkdirTree(path: string): void };
  globals: { set(name: string, value: unknown): void; delete(name: string): void };
  loadPackage(name: string): Promise<void>;
  unpackArchive(bytes: Uint8Array, format: 'zip', options: { extractDir: string }): void;
  runPythonAsync(code: string): Promise<unknown>;
  toPy(value: unknown): PyProxy;
  /** The Emscripten module; `HEAP8` views the whole WebAssembly memory, which only grows. */
  _module: { HEAP8: { length: number } };
}
let runtime: Promise<Pyodide> | undefined;

let runtimeIdentity: string | undefined;
let applicationSha256: string | undefined;
/** Where the loaded runtime's klattwerk wheel is, when its manifest has one. */
let synthesisWheel: { manifestUrl: string; asset: Asset } | undefined;
let synthesis: Promise<void> | undefined;

export function getRuntime(manifestUrl: string, expectedApplicationSha256?: string, progress?: (message: string) => void): Promise<Pyodide> {
  const identity = `${manifestUrl}#${expectedApplicationSha256 ?? ''}`;
  if (runtimeIdentity && runtimeIdentity !== identity) throw new ApplicationError('PACKAGE_FAILURE', 'Worker runtime version is already pinned.');
  runtimeIdentity = identity;
  // A failed download or integrity check is a package failure, which the page answers by
  // verifying the installed package again.
  runtime ??= loadRuntime(manifestUrl, expectedApplicationSha256, progress).catch((error: unknown) => {
    if (error instanceof ApplicationError) throw error;
    const mapped = mappedError(error);
    throw new ApplicationError(mapped.code === 'RESOURCE_EXHAUSTED' ? mapped.code : 'PACKAGE_FAILURE', mapped.message);
  });
  return runtime;
}

/** SHA-256 of the loaded application package; reports carry it so browser results are distinguishable from native ones. */
export function loadedApplicationSha256(): string {
  if (!applicationSha256) throw new ApplicationError('PACKAGE_FAILURE', 'The acoustic runtime is not loaded.');
  return applicationSha256;
}

/**
 * Installs klattwerk's render wheel into the loaded runtime on the first synthesis request: the
 * wheel is read from the installed runtime package, checked against its manifest SHA-256 and
 * unpacked next to `application.zip`. A failed attempt is retried by the next request.
 */
export function installSynthesis(py: Pyodide): Promise<void> {
  synthesis ??= (async () => {
    if (!synthesisWheel) throw new ApplicationError('CAPABILITY_UNAVAILABLE', 'Synthesis is unavailable in this browser.');
    let bytes: Uint8Array;
    try {
      bytes = await fetchVerifiedAsset(synthesisWheel.manifestUrl, synthesisWheel.asset);
    } catch (error) {
      throw new ApplicationError('PACKAGE_FAILURE', error instanceof Error ? error.message : String(error));
    }
    py.unpackArchive(bytes, 'zip', { extractDir: '/home/pyodide' });
  })();
  synthesis.catch(() => { synthesis = undefined; });
  return synthesis;
}

async function loadRuntime(manifestUrl: string, expectedHash?: string, progress?: (message: string) => void): Promise<Pyodide> {
  if (typeof WebAssembly !== 'object' || !globalThis.crypto?.subtle) {
    throw new ApplicationError('UNSUPPORTED_BROWSER', 'WebAssembly and secure-context cryptography are required.');
  }
  const response = await fetch(manifestUrl);
  if (!response.ok) throw new ApplicationError('PACKAGE_FAILURE', `Runtime manifest HTTP ${response.status}.`);
  const manifest = parseRuntimeManifest(await response.json());
  if (manifest.versions.pyodide !== '0.29.5' || manifest.versions.python !== '3.13.2' || manifest.versions.numpy !== '2.2.5' ||
      manifest.versions.parselmouth !== '0.4.7' || manifest.versions.praat !== '6.1.38' ||
      (expectedHash && expectedHash !== manifest.application.sha256)) {
    throw new ApplicationError('PACKAGE_FAILURE', 'The acoustic runtime and application versions are incompatible.');
  }
  const asset = (name: string): Asset => {
    const found = manifest.pyodide.files.find(file => file.path === `${manifest.pyodide.index_url}${name}`);
    if (!found) throw new ApplicationError('PACKAGE_FAILURE', `Runtime asset missing: ${name}`);
    return found;
  };
  const numpy = manifest.pyodide.files.find(file => /\/numpy-.*\.whl$/.test(file.path));
  if (!numpy) throw new ApplicationError('PACKAGE_FAILURE', 'NumPy runtime package is missing.');
  progress?.('Verifying acoustic runtime packages');
  const required = [asset('pyodide.mjs'), asset('pyodide.asm.js'), asset('pyodide.asm.wasm'),
    asset('python_stdlib.zip'), asset('pyodide-lock.json'), numpy, manifest.parselmouth, manifest.application];
  const verified = new Map<string, Uint8Array>();
  for (const file of required) verified.set(new URL(file.path, manifestUrl).href, await fetchVerifiedAsset(manifestUrl, file));
  const bytes = (file: Asset) => verified.get(new URL(file.path, manifestUrl).href)!;
  if (!WebAssembly.validate(bytes(asset('pyodide.asm.wasm')) as Uint8Array<ArrayBuffer>)) {
    throw new ApplicationError('UNSUPPORTED_BROWSER', 'This browser cannot execute the acoustic WebAssembly runtime.');
  }
  const blobs: string[] = [];
  const moduleUrl = (file: Asset) => {
    const url = URL.createObjectURL(new Blob([bytes(file) as BlobPart], { type: 'text/javascript' }));
    blobs.push(url);
    return url;
  };
  const originalFetch = globalThis.fetch;
  // Pyodide's loader requests WASM, stdlib and wheels internally. Serve the exact verified bytes.
  globalThis.fetch = async (input) => {
    const url = typeof input === 'string' ? input : input instanceof URL ? input.href : input.url;
    const content = verified.get(new URL(url, manifestUrl).href);
    if (content) return new Response(content.slice() as BodyInit, { headers: { 'Content-Type': url.endsWith('.wasm') ? 'application/wasm' : 'application/octet-stream' } });
    throw new ApplicationError('PACKAGE_FAILURE', `Unverified runtime asset requested: ${url}`);
  };
  try {
    progress?.('Starting acoustic runtime');
    await import(/* @vite-ignore */ moduleUrl(asset('pyodide.asm.js')));
    const loader = await import(/* @vite-ignore */ moduleUrl(asset('pyodide.mjs'))) as {
      loadPyodide(options: Record<string, unknown>): Promise<Pyodide>;
    };
    const py = await loader.loadPyodide({
      indexURL: new URL(manifest.pyodide.index_url, manifestUrl).href,
      lockFileContents: new TextDecoder().decode(bytes(asset('pyodide-lock.json'))),
      packageBaseUrl: new URL(manifest.pyodide.index_url, manifestUrl).href,
      env: { VOCAL_ANALYZER_DATA_DIR: '/tmp/vocal-browser/data', VOCAL_ANALYZER_CONFIG_DIR: '/tmp/vocal-browser/config' },
    });
    await py.loadPackage('numpy');
    py.unpackArchive(bytes(manifest.parselmouth), 'zip', { extractDir: '/home/pyodide' });
    py.unpackArchive(bytes(manifest.application), 'zip', { extractDir: '/home/pyodide' });
    const actual = await py.runPythonAsync(`
import json, platform, numpy, parselmouth
json.dumps([platform.python_version(), numpy.__version__, parselmouth.__version__, parselmouth.PRAAT_VERSION])
`);
    const expectedVersions = [manifest.versions.python, manifest.versions.numpy, manifest.versions.parselmouth, manifest.versions.praat];
    if (typeof actual !== 'string' || JSON.stringify(JSON.parse(actual)) !== JSON.stringify(expectedVersions)) {
      throw new ApplicationError('PACKAGE_FAILURE', 'Loaded acoustic runtime versions do not match the manifest.');
    }
    applicationSha256 = manifest.application.sha256;
    synthesisWheel = manifest.synthesis && { manifestUrl, asset: manifest.synthesis };
    return py;
  } finally {
    globalThis.fetch = originalFetch;
    blobs.forEach(url => URL.revokeObjectURL(url));
    verified.clear();
  }
}
