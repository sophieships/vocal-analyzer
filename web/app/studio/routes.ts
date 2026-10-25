// The hash routes: each route name and the id of the view it shows.
export const ROUTES: Record<string, string> = {
  home: 'home-view',
  analyze: 'analyzer-view',
  practice: 'practice-view',
  settings: 'settings-view',
  benchmarks: 'benchmark-view',
};
const DEFAULT_ROUTE = 'home';

export function parseRoute() {
  const raw = (window.location.hash || '').replace(/^#/, '');
  const slash = raw.indexOf('/');
  const name = slash === -1 ? raw : raw.slice(0, slash);
  const arg = slash === -1 ? null : raw.slice(slash + 1);
  return Object.prototype.hasOwnProperty.call(ROUTES, name)
    ? { route: name, arg: arg || null }
    : { route: DEFAULT_ROUTE, arg: null };
}
