import { createHash } from 'node:crypto';
import { createReadStream } from 'node:fs';
import { readdir, readFile, stat } from 'node:fs/promises';
import { resolve, relative, sep } from 'node:path';

export const MAX_FILE_BYTES = 25 * 1024 * 1024;
export const MAX_FILES = 20_000;

// Paths that assembly writes or that Pages reserves; an application build must not contain them.
export function isDeploymentPath(path) {
  return (
    [
      'release.json',
      'delivery.json',
      'revoked-releases.json',
      '_headers',
      '_worker.js',
      '_redirects',
      'sources.html',
      'sources.js',
      '404.html',
    ].includes(path) || /^(runtime|sources|models|functions|docs)\//.test(path)
  );
}

export function localPath(root, name) {
  const path = resolve(root, name);
  if (
    !name ||
    name.includes('\\') ||
    name.startsWith('/') ||
    relative(root, path).split(sep).includes('..')
  ) {
    throw new Error(`Invalid release path: ${name}`);
  }
  return path;
}

export async function digest(path) {
  const hash = createHash('sha256');
  for await (const bytes of createReadStream(path)) hash.update(bytes);
  return hash.digest('hex');
}

export async function inventory(root, directory = root) {
  const files = [];
  for (const entry of await readdir(directory, { withFileTypes: true })) {
    const path = resolve(directory, entry.name);
    if (entry.isSymbolicLink()) throw new Error(`Release contains symbolic link: ${path}`);
    if (entry.isDirectory()) files.push(...(await inventory(root, path)));
    else
      files.push({
        path: relative(root, path).split(sep).join('/'),
        size_bytes: (await stat(path)).size,
        sha256: await digest(path),
      });
  }
  return files.sort((a, b) => a.path.localeCompare(b.path, 'en'));
}

export function checkLimits(files) {
  if (files.length > MAX_FILES)
    throw new Error(`${files.length} files exceeds Pages limit ${MAX_FILES}`);
  for (const file of files) {
    if (file.size_bytes > MAX_FILE_BYTES)
      throw new Error(
        `${file.path}: ${file.size_bytes} bytes exceeds Pages limit ${MAX_FILE_BYTES}`
      );
  }
}

export async function readJson(path) {
  return JSON.parse(await readFile(path, 'utf8'));
}

export async function verifyFile(root, file) {
  const path = localPath(root, file.path);
  if ((await stat(path)).size !== file.size_bytes || (await digest(path)) !== file.sha256) {
    throw new Error(`Artifact integrity mismatch: ${file.path}`);
  }
}

export function shellVersion(files) {
  const hash = createHash('sha256');
  for (const file of [...files].sort((a, b) => (a.path < b.path ? -1 : a.path > b.path ? 1 : 0))) {
    hash.update(file.path.replace(/^\//, '') + '\0');
    hash.update(Buffer.from(file.sha256, 'hex'));
  }
  return hash.digest('hex');
}
