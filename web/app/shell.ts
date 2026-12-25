import { applicationMode } from './application/mode';
import { header, type HeaderBack } from './components/header';
import { offlineNoticeSlot } from './components/offline-notice';
import { sidebar } from './components/sidebar';
import { tabBar } from './components/tab-bar';
import { showLibraryTop } from './studio/library-scroll';
import { parseRoute, ROUTES, type Route } from './studio/routes';
import { theme } from './theme';

// The app shell: the sidebar from 640 px, the phone header and tab bar under it, around the
// surfaces. It reads the route, the theme and the connection; it reads no application data.

const chrome = {
  onNavigate: openAtTop,
  onToggleTheme: () => theme.toggle(),
  // The offline notice (Notice, kind Offline) listens for this and opens again.
  onOffline: () => window.dispatchEvent(new CustomEvent('va-offline-notice')),
};
const side = sidebar(chrome);
const top = header(chrome);
const tabs = tabBar(chrome);
document.body.prepend(side.root, top.root);
document.body.append(tabs.root);

let arrival = new AbortController();

// A page chosen from the shell opens at its top, and the current page's own link returns to it.
// The scroll waits until the new page shows: the browser keeps the place in the page being left,
// where Back returns. The library moves the focus to the row last opened, which can be far down,
// so the focus goes back to the link.
function openAtTop(event: MouseEvent) {
  if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return; // opens elsewhere
  const link = event.currentTarget as HTMLAnchorElement;
  arrival.abort(); // a press that never changed the page leaves nothing for a later Back
  arrival = new AbortController();
  const { signal } = arrival;
  const focused = document.activeElement;
  const toTop = () => {
    const library = document.getElementById('studio-library');
    if (library && parseRoute().route === 'recordings') showLibraryTop(library);
    window.scrollTo({ top: 0, behavior: 'instant' });
    if (document.activeElement !== focused) link.focus({ preventScroll: true });
  };
  if (link.hash === window.location.hash) toTop();
  else window.addEventListener('hashchange', toTop, { once: true, signal });
}

let back: HeaderBack | null = null;
let running = false;
let scrolled = false;
// Practice's transport takes the tab bar's place from Start until the recap resolves, and the
// Recordings list's Select bar takes it while Select mode is on.
let transportShown = false;
let selectBarShown = false;

function syncTabs(route: string) {
  tabs.root.hidden =
    (transportShown && route === 'practice') || (selectBarShown && route === 'recordings');
}

function syncHeaderState(route: Route) {
  top.setState(
    running ? 'running' : back ? 'back' : scrolled ? 'scrolled' : 'rest',
    ROUTES[route].label
  );
  document.documentElement.dataset.header = scrolled && !back && !running ? 'scrolled' : 'rest';
}

// Scrolled: the page's heading has gone under the header. A heading with no box (the library's
// heading while the reading shows) has not; hiding it crosses no threshold, so the scroll handler
// below checks for it. A view that draws its heading again detaches the observed one, which the
// observer reports; it then follows the new heading.
let observed: Element | null = null;
const headingObserver =
  typeof IntersectionObserver === 'function'
    ? new IntersectionObserver(
        (entries) => {
          const entry = entries[entries.length - 1];
          if (!entry.target.isConnected) {
            followHeading(parseRoute().route);
            return;
          }
          const box = entry.boundingClientRect;
          scrolled = !entry.isIntersecting && box.height > 0 && box.top < entry.rootBounds!.top;
          syncHeaderState(parseRoute().route);
        },
        { rootMargin: '-56px 0px 0px 0px' }
      )
    : null;
function followHeading(route: Route) {
  const heading = document.getElementById(ROUTES[route].viewId)?.querySelector('h1') || null;
  if (!headingObserver || heading === observed) return;
  if (observed) headingObserver.unobserve(observed);
  observed = heading;
  scrolled = false;
  if (heading) headingObserver.observe(heading);
}

function applyRoute() {
  const { route } = parseRoute();
  side.setCurrent(route);
  tabs.setCurrent(route);
  syncTabs(route);
  followHeading(route);
  syncHeaderState(route);
}

function syncTheme() {
  side.setTheme(theme.get());
  top.setTheme(theme.get());
}

// The browser build's offline notice, at the top of the surface (components/offline-notice.ts).
const offline =
  applicationMode === 'browser' ? offlineNoticeSlot(top.root, () => navigator.onLine) : null;
function syncConnection() {
  side.setOffline(!navigator.onLine);
  top.setOffline(!navigator.onLine);
  offline?.sync();
}

window.addEventListener('hashchange', applyRoute);
// A view that drew no heading yet when its route opened is followed once the page scrolls.
window.addEventListener(
  'scroll',
  () => {
    if (!observed?.isConnected) {
      followHeading(parseRoute().route);
      return;
    }
    if (scrolled && observed.getBoundingClientRect().height === 0) {
      scrolled = false;
      syncHeaderState(parseRoute().route);
    }
  },
  { passive: true }
);
window.addEventListener('va-theme-change', syncTheme);
window.addEventListener('online', syncConnection);
window.addEventListener('offline', syncConnection);
window.addEventListener('va-offline-notice', () => offline?.reopen());
// The surfaces not yet redesigned set their text in Archivo, which used to be in use from the
// first paint through the old header. The shell's text is in Atkinson, so the faces index.html
// preloads are loaded here: a surface shown before its face finished loading would be laid out in
// the fallback and move when the face arrives (font-display: optional, fonts.css).
for (const face of ['400 1em Archivo', '600 1em Archivo', '700 1em Archivo']) {
  void document.fonts?.load(face);
}
applyRoute();
syncTheme();
syncConnection();

export const shell = {
  /** Practice's transport replaces the tab bar on #practice while `docked` (from Start until the
   *  recap resolves); the sidebar collapses to its icons while `running` (from Start until Stop). */
  setTransport(docked: boolean, running: boolean) {
    transportShown = docked;
    syncTabs(parseRoute().route);
    document.documentElement.toggleAttribute('data-take', running);
  },
  /** Whether the Recordings list is in Select mode: its Select bar replaces the tab bar on #recordings. */
  setSelectBar(on: boolean) {
    selectBarShown = on;
    syncTabs(parseRoute().route);
  },
  /** The phone header's Back state, or null for the page's own state. */
  setBack(this: void, config: HeaderBack | null) {
    back = config;
    if (config) top.setBack(config);
    syncHeaderState(parseRoute().route);
  },
  /** Focuses the phone header's Back while it shows. */
  focusBack() {
    top.focusBack();
  },
  /** The phone header's Running state shows `content`; null returns to the page's own state. */
  setHeaderSlot(content: Node | null) {
    running = content !== null;
    top.setSlot(content);
    syncHeaderState(parseRoute().route);
  },
};
