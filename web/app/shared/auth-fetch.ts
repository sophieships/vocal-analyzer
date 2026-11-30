export const STORAGE_KEY = 'va.remoteAuthKey';
const HEADER = 'X-Vocal-Auth';
const MUTATING = ['POST', 'PUT', 'PATCH', 'DELETE'];
type StorageWindow = Pick<Window, 'localStorage'>;

function pathOf(url: string) {
  try {
    return new URL(url, 'http://localhost').pathname;
  } catch {
    return url;
  }
}

export function isMutatingApiRequest(method: string | undefined, url: string) {
  return MUTATING.includes((method || 'GET').toUpperCase()) && pathOf(url).startsWith('/api/');
}

export function withAuthHeader(init: RequestInit | undefined, key: string): RequestInit {
  const merged: Record<string, string> = {};
  const headers = init?.headers;
  if (headers instanceof Headers)
    headers.forEach((value, name) => {
      merged[name] = value;
    });
  else if (Array.isArray(headers)) {
    for (const [name, value] of headers) merged[name] = value;
  } else if (headers) Object.assign(merged, headers);
  merged[HEADER] = key;
  return { ...init, headers: merged };
}

export function getKey(win: StorageWindow) {
  try {
    return win.localStorage?.getItem(STORAGE_KEY) || null;
  } catch {
    return null;
  }
}

export function setKey(win: StorageWindow, value: string | null | undefined) {
  try {
    const store = win.localStorage;
    if (!store) return;
    const trimmed = (value || '').trim();
    if (trimmed) store.setItem(STORAGE_KEY, trimmed);
    else store.removeItem(STORAGE_KEY);
  } catch {
    /* Device storage may be disabled. */
  }
}

export function authErrorMessage(status: number | undefined) {
  if (status === 401) {
    return (
      'This server needs your access key to save. Set it in ' +
      'Settings → Remote access, then try again.'
    );
  }
  if (status === 403) {
    return (
      'Your access key was refused. Update it in ' + 'Settings → Remote access, then try again.'
    );
  }
  return null;
}

export function authorizedFetch(original: typeof fetch, win: StorageWindow): typeof fetch {
  return (input, init) => {
    const isRequest = input instanceof Request;
    const url = isRequest ? input.url : String(input);
    const method = init?.method || (isRequest ? input.method : undefined);
    const key = isMutatingApiRequest(method, url) ? getKey(win) : null;
    return original(input, key ? withAuthHeader(init, key) : init);
  };
}
