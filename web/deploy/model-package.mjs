import { resolve } from 'node:path';
import { digest, inventory, readJson, verifyFile } from './release.mjs';

// A model package (web/app/inference/speaker-package.py) is published unchanged under the
// SHA-256 of its manifest. Every file must be an asset of the manifest and match it.
export async function modelPackage(directory) {
  const manifest = await readJson(resolve(directory, 'manifest.json'));
  if (
    manifest.schema_version !== 1 ||
    manifest.kind !== 'model' ||
    !manifest.package_id ||
    !manifest.version ||
    !Array.isArray(manifest.assets)
  ) {
    throw new Error('Unsupported model package manifest');
  }
  for (const asset of manifest.assets) await verifyFile(directory, asset);
  const files = await inventory(directory);
  for (const file of files) {
    if (file.path !== 'manifest.json' && !manifest.assets.some((asset) => asset.path === file.path))
      throw new Error(`Unverified model package file: ${file.path}`);
  }
  for (const file of manifest.files ?? []) {
    if (!file.parts.every((part) => manifest.assets.some((asset) => asset.path === part)))
      throw new Error(`Model package file has a missing part: ${file.path}`);
  }
  const manifestSha256 = await digest(resolve(directory, 'manifest.json'));
  return {
    directory,
    files,
    base: `models/${manifestSha256}`,
    manifest,
    descriptor: {
      packageId: `${manifest.package_id}@${manifest.version}`,
      manifestUrl: `/models/${manifestSha256}/manifest.json`,
      manifestSha256,
      downloadBytes: manifest.assets.reduce((sum, asset) => sum + asset.size_bytes, 0),
    },
  };
}
