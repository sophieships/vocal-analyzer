import { sha256Hex } from '../application/sha256';

export interface Asset {
  path: string;
  sha256: string;
  size_bytes: number;
  uncompressed_size_bytes?: number;
}

export interface RuntimeManifest {
  schema_version: 1;
  runtime_id: string;
  versions: Record<string, string>;
  pyodide: { index_url: string; files: Asset[] };
  parselmouth: Asset;
  application: Asset & { source_revision: string; worker_protocol_version: 1 };
  source: Asset;
  build_record: Asset;
  required_capabilities?: string[];
  licenses?: { title: string; url: string }[];
  estimated_memory_bytes?: number;
}

export interface ModelManifest {
  schema_version: 1;
  kind: 'model';
  package_id: string;
  version: string;
  versions: Record<string, string>;
  assets: Asset[];
  files?: (Asset & { parts: string[] })[];
  required_capabilities: string[];
  source?: Asset;
  licenses?: { title: string; url: string }[];
  estimated_memory_bytes?: number;
}

export type PackageManifest = RuntimeManifest | ModelManifest;
export interface ShellManifest {
  version: string;
  files: Asset[];
}
export interface DownloadOptions {
  signal?: AbortSignal;
  onProgress?: (received: number, total: number) => void;
  onHeaders?: (headers: Headers) => void;
}

function object(value: unknown): Record<string, unknown> {
  if (!value || typeof value !== 'object' || Array.isArray(value))
    throw new Error('Invalid package manifest');
  return value as Record<string, unknown>;
}

function text(value: unknown): string {
  if (typeof value !== 'string' || !value) throw new Error('Missing package manifest string');
  return value;
}

function bytes(value: unknown): number {
  if (typeof value !== 'number' || !Number.isSafeInteger(value) || value < 0)
    throw new Error('Invalid package byte size');
  return value;
}

function asset(value: unknown, external = false): Asset {
  const data = object(value);
  const path = text(data.path);
  if (!external && !/^[A-Za-z0-9_./@+-]+$/.test(path))
    throw new Error(`Invalid package asset path: ${path}`);
  const url = new URL(path, 'https://package.invalid/');
  if (
    (!external && (url.origin !== 'https://package.invalid' || path.startsWith('/'))) ||
    path.split('/').some((part) => part === '..' || part === '.') ||
    /[?#\\]/.test(path)
  ) {
    throw new Error(`Invalid package asset path: ${path}`);
  }
  if (external && !['http:', 'https:'].includes(url.protocol))
    throw new Error('Invalid source URL');
  const sha256 = text(data.sha256);
  if (!/^[a-f0-9]{64}$/.test(sha256)) throw new Error(`Invalid SHA-256: ${path}`);
  return {
    path,
    sha256,
    size_bytes: bytes(data.size_bytes),
    ...(data.uncompressed_size_bytes === undefined
      ? {}
      : { uncompressed_size_bytes: bytes(data.uncompressed_size_bytes) }),
  };
}

function common(data: Record<string, unknown>): void {
  if (data.schema_version !== 1) throw new Error('Unsupported package manifest version');
  const versions = object(data.versions);
  for (const value of Object.values(versions)) text(value);
  if (
    data.required_capabilities !== undefined &&
    (!Array.isArray(data.required_capabilities) ||
      data.required_capabilities.some((value) => typeof value !== 'string'))
  )
    throw new Error('Invalid package capabilities');
  if (data.estimated_memory_bytes !== undefined) bytes(data.estimated_memory_bytes);
  if (data.licenses !== undefined) {
    if (!Array.isArray(data.licenses)) throw new Error('Invalid license links');
    for (const value of data.licenses) {
      const license = object(value);
      text(license.title);
      if (!['https:', 'http:'].includes(new URL(text(license.url)).protocol))
        throw new Error('Invalid license URL');
    }
  }
}

function unique(assets: Asset[]): void {
  if (new Set(assets.map((item) => item.path)).size !== assets.length)
    throw new Error('Duplicate package asset path');
  if (assets.some((item) => item.path === 'manifest.json'))
    throw new Error('Reserved package asset path');
}

export function parseRuntimeManifest(value: unknown): RuntimeManifest {
  const data = object(value);
  common(data);
  text(data.runtime_id);
  const runtime = object(data.pyodide);
  const index = text(runtime.index_url);
  if (
    !index.endsWith('/') ||
    index.startsWith('/') ||
    index.includes('..') ||
    /[:?#\\]/.test(index)
  )
    throw new Error('Invalid runtime index URL');
  if (!Array.isArray(runtime.files) || !runtime.files.length)
    throw new Error('Runtime has no assets');
  runtime.files.forEach((item) => asset(item));
  asset(data.parselmouth);
  asset(data.application);
  const application = object(data.application);
  text(application.source_revision);
  if (application.worker_protocol_version !== 1)
    throw new Error('Unsupported application worker protocol');
  asset(data.source, true);
  asset(data.build_record);
  // eslint-disable-next-line no-restricted-syntax -- fields validated above before narrowing
  const result = data as unknown as RuntimeManifest;
  unique(packageAssets(result));
  return result;
}

export function parseModelManifest(value: unknown): ModelManifest {
  const data = object(value);
  common(data);
  if (data.kind !== 'model') throw new Error('Invalid model package kind');
  text(data.package_id);
  text(data.version);
  if (!Array.isArray(data.assets) || !data.assets.length)
    throw new Error('Model package has no assets');
  data.assets.forEach((item) => asset(item));
  if (!Array.isArray(data.required_capabilities)) throw new Error('Missing model capabilities');
  if (data.source !== undefined) asset(data.source, true);
  // eslint-disable-next-line no-restricted-syntax -- fields validated above before narrowing
  const result = data as unknown as ModelManifest;
  unique(result.assets);
  if (data.files !== undefined) {
    if (!Array.isArray(data.files)) throw new Error('Invalid package files');
    const paths = new Set(result.assets.map((item) => item.path));
    for (const value of data.files) {
      const file = asset(value);
      const parts = object(value).parts;
      if (
        paths.has(file.path) ||
        !Array.isArray(parts) ||
        !parts.length ||
        new Set(parts).size !== parts.length
      )
        throw new Error('Invalid package file parts');
      paths.add(file.path);
      let size = 0;
      for (const path of parts) {
        const part = result.assets.find((item) => item.path === path);
        if (!part) throw new Error('Package file refers to an undeclared part');
        size += part.size_bytes;
      }
      if (size !== file.size_bytes) throw new Error('Package parts do not match logical file size');
    }
  }
  return result;
}

export function parsePackageManifest(value: unknown): PackageManifest {
  return object(value).kind === 'model' ? parseModelManifest(value) : parseRuntimeManifest(value);
}

export function parseShellManifest(value: unknown): ShellManifest {
  const data = object(value);
  const version = text(data.version);
  if (!/^[a-f0-9]{64}$/.test(version) || !Array.isArray(data.files) || !data.files.length)
    throw new Error('Invalid application shell inventory');
  const files = data.files.map((value) => {
    const item = asset(value, true);
    if (!item.path.startsWith('/') || item.path.startsWith('//'))
      throw new Error('Shell assets must use local absolute paths');
    return item;
  });
  unique(files);
  return { version, files };
}

export function packageId(manifest: PackageManifest): string {
  return 'runtime_id' in manifest
    ? manifest.runtime_id
    : `${manifest.package_id}@${manifest.version}`;
}

export function packageAssets(manifest: PackageManifest): Asset[] {
  return 'runtime_id' in manifest
    ? [...manifest.pyodide.files, manifest.parselmouth, manifest.application]
    : manifest.assets;
}

export async function verifyAsset(data: Uint8Array, asset: Asset): Promise<void> {
  if (data.byteLength !== asset.size_bytes || (await sha256Hex(data)) !== asset.sha256)
    throw new Error(`Package integrity check failed: ${asset.path}`);
}

export async function fetchVerifiedAsset(
  manifestUrl: string,
  asset: Asset,
  options: DownloadOptions = {}
): Promise<Uint8Array> {
  const response = await fetch(new URL(asset.path, manifestUrl), { signal: options.signal });
  if (!response.ok || !response.body)
    throw new Error(`Package download failed: ${asset.path} (${response.status})`);
  options.onHeaders?.(new Headers(response.headers));
  const data = new Uint8Array(asset.size_bytes);
  const reader = response.body.getReader();
  let received = 0;
  try {
    while (true) {
      options.signal?.throwIfAborted();
      const { done, value } = await reader.read();
      if (done) break;
      received += value.byteLength;
      if (received > data.byteLength)
        throw new Error(`Package asset exceeds declared size: ${asset.path}`);
      data.set(value, received - value.byteLength);
      options.onProgress?.(received, asset.size_bytes);
    }
  } finally {
    await reader.cancel();
    reader.releaseLock();
  }
  if (received !== asset.size_bytes) throw new Error(`Incomplete package asset: ${asset.path}`);
  await verifyAsset(data, asset);
  return data;
}
