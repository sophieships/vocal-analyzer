import type { PackageLease } from './installer';
import { packageAssets, verifyAsset } from './manifest';

export async function readPackageFile(
  lease: Pick<PackageLease, 'manifest' | 'readAsset'>,
  path: string
): Promise<Uint8Array> {
  if (packageAssets(lease.manifest).some((asset) => asset.path === path))
    return lease.readAsset(path);
  const file =
    'files' in lease.manifest
      ? lease.manifest.files?.find((item) => item.path === path)
      : undefined;
  if (!file) throw new Error(`File is not declared by package: ${path}`);
  const bytes = new Uint8Array(file.size_bytes);
  let offset = 0;
  for (const part of file.parts) {
    const data = await lease.readAsset(part);
    bytes.set(data, offset);
    offset += data.byteLength;
  }
  await verifyAsset(bytes, file);
  return bytes;
}
