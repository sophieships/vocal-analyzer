import { hasOpenSheet } from '../components/sheet';

export const ROUTES = {
  practice: { viewId: 'practice-view', label: 'Practice' },
  recordings: {
    viewId: 'analyzer-view',
    label: 'Recordings',
    readingTitle: 'Analysis',
    comparisonTitle: 'Compare',
  },
  progress: { viewId: 'progress-view', label: 'Progress' },
  settings: { viewId: 'settings-view', label: 'Settings' },
  benchmarks: { viewId: 'benchmark-view', label: 'Benchmarks' },
};
export type Route = keyof typeof ROUTES;
const DEFAULT_ROUTE = 'practice';
// Old links and bookmarks still open: #analyze and #studio (with their argument) are Recordings,
// and #home, whose page is gone, is Practice. A URL with no hash is Practice too, so the address
// always names the page and every view's own route check agrees with the router.
const LEGACY_ROUTES: Array<[pattern: RegExp, route: string]> = [
  [/^#(?:analyze|studio)(?=\/|$)/, '#recordings'],
  [/^#home(?:\/.*)?$/, '#practice'],
  [/^#?$/, '#practice'],
];

function currentRoute(hash: string): string {
  for (const [pattern, route] of LEGACY_ROUTES)
    if (pattern.test(hash)) return hash.replace(pattern, route);
  return hash;
}

// Rewrites a legacy or empty link to its current route in place, so Back never returns to it.
// It runs when this module loads and before the views' own hashchange listeners, which register
// after it; parseRoute reads a legacy hash as its current route for any listener registered earlier.
function redirectLegacyRoute(): void {
  const hash = window.location.hash || '';
  const current = currentRoute(hash);
  if (current !== hash) window.history.replaceState(null, '', current);
}
redirectLegacyRoute();
window.addEventListener('hashchange', redirectLegacyRoute);

export function parseRoute(): { route: Route; arg: string | null } {
  const raw = currentRoute(window.location.hash || '').replace(/^#/, '');
  const slash = raw.indexOf('/');
  const name = slash === -1 ? raw : raw.slice(0, slash);
  const arg = slash === -1 ? null : raw.slice(slash + 1);
  return Object.prototype.hasOwnProperty.call(ROUTES, name)
    ? { route: name as Route, arg: arg || null }
    : { route: DEFAULT_ROUTE, arg: null };
}

let pendingFocus: ReturnType<typeof parseRoute> | undefined;

export function requestRouteFocus(destination?: ReturnType<typeof parseRoute>) {
  pendingFocus = destination;
}

/** Whether focus is already asked for at this destination, by a cover that closed onto it (first run). */
export function routeFocusRequested({ route, arg }: ReturnType<typeof parseRoute>) {
  return pendingFocus?.route === route && pendingFocus.arg === arg;
}

export function focusRenderedRoute(route: Route, arg: string | null = null, scope?: HTMLElement) {
  if (!routeFocusRequested({ route, arg })) return;
  const current = parseRoute();
  if (current.route !== route || current.arg !== arg) return;
  pendingFocus = undefined;
  if (hasOpenSheet()) return;
  const active = document.activeElement;
  if (
    active &&
    active !== document.body &&
    active.isConnected &&
    !active.closest('[hidden], .hidden')
  )
    return;
  const view = scope ?? document.getElementById(ROUTES[route].viewId);
  const heading = [...(view?.querySelectorAll<HTMLElement>('h1') ?? [])].find(
    (node) => node.getClientRects().length > 0
  );
  const target = heading ?? view;
  target?.setAttribute('tabindex', '-1');
  target?.focus();
}
