export const PACKAGE_CACHE_PREFIX = 'vocal-package-v1:';
export const PACKAGE_PATH = '/runtime-packages/';

export function packageCache(id: string): string {
  return PACKAGE_CACHE_PREFIX + encodeURIComponent(id);
}

export function packageBase(id: string, origin: string): string {
  return new URL(`${PACKAGE_PATH}${encodeURIComponent(id)}/`, origin).href;
}

export function packageRequest(url: URL): { id: string; base: string } | null {
  if (!url.pathname.startsWith(PACKAGE_PATH)) return null;
  const encoded = url.pathname.slice(PACKAGE_PATH.length).split('/')[0];
  if (!encoded) return null;
  const id = decodeURIComponent(encoded);
  return { id, base: packageBase(id, url.origin) };
}
