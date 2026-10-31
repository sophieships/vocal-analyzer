// The hash routes: each route name and the id of the view it shows. The app opens on Practice.
export const ROUTES: Record<string, string> = {
  practice: 'practice-view',
  recordings: 'analyzer-view',
  progress: 'progress-view',
  settings: 'settings-view',
  benchmarks: 'benchmark-view',
};
const DEFAULT_ROUTE = 'practice';
// Old links and bookmarks still open: #analyze and #studio (with their argument) are Recordings,
// and #home, whose page is gone, is Practice.
const LEGACY_ROUTES: Array<[pattern: RegExp, route: string]> = [
  [/^#(?:analyze|studio)(?=\/|$)/, '#recordings'],
  [/^#home(?:\/.*)?$/, '#practice'],
];

function currentRoute(hash: string): string {
  for (const [pattern, route] of LEGACY_ROUTES) if (pattern.test(hash)) return hash.replace(pattern, route);
  return hash;
}

// Rewrites a legacy link to its current route in place, so Back never returns to the old hash.
// It runs when this module loads and before the views' own hashchange listeners, which register
// after it; parseRoute reads a legacy hash as its current route for any listener registered earlier.
function redirectLegacyRoute(): void {
  const hash = window.location.hash || '';
  const current = currentRoute(hash);
  if (current !== hash) window.history.replaceState(null, '', current);
}
redirectLegacyRoute();
window.addEventListener('hashchange', redirectLegacyRoute);

export function parseRoute() {
  const raw = currentRoute(window.location.hash || '').replace(/^#/, '');
  const slash = raw.indexOf('/');
  const name = slash === -1 ? raw : raw.slice(0, slash);
  const arg = slash === -1 ? null : raw.slice(slash + 1);
  return Object.prototype.hasOwnProperty.call(ROUTES, name)
    ? { route: name, arg: arg || null }
    : { route: DEFAULT_ROUTE, arg: null };
}
