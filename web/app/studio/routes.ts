// The hash routes: each route name and the id of the view it shows.
export const ROUTES: Record<string, string> = {
  home: 'home-view',
  studio: 'analyzer-view',
  practice: 'practice-view',
  settings: 'settings-view',
  benchmarks: 'benchmark-view',
};
const DEFAULT_ROUTE = 'home';
// Studio's routes were #analyze and #analyze/<id>; old links and bookmarks still open Studio.
const LEGACY_STUDIO = /^#analyze(?=\/|$)/;

// Rewrites an #analyze link to its #studio route in place, so Back never returns to the old hash.
// It runs when this module loads and before the views' own hashchange listeners, which register
// after it; parseRoute reads #analyze as #studio for any listener registered earlier.
function redirectLegacyRoute(): void {
  const hash = window.location.hash || '';
  if (LEGACY_STUDIO.test(hash)) window.history.replaceState(null, '', hash.replace(LEGACY_STUDIO, '#studio'));
}
redirectLegacyRoute();
window.addEventListener('hashchange', redirectLegacyRoute);

export function parseRoute() {
  const raw = (window.location.hash || '').replace(LEGACY_STUDIO, '#studio').replace(/^#/, '');
  const slash = raw.indexOf('/');
  const name = slash === -1 ? raw : raw.slice(0, slash);
  const arg = slash === -1 ? null : raw.slice(slash + 1);
  return Object.prototype.hasOwnProperty.call(ROUTES, name)
    ? { route: name, arg: arg || null }
    : { route: DEFAULT_ROUTE, arg: null };
}
