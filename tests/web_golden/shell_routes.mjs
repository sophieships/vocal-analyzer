// jsdom harness for the app shell around the surfaces: the hash routes, the sidebar, the phone
// header and the phone tab bar, booted from index.html the way a page load boots them.
//
// Usage: node shell_routes.mjs <case>   (prints "OK" on success)
// Each case boots a fresh shell and self-asserts; see CASES at the bottom.

import assert from 'node:assert';

import { VirtualConsole } from 'jsdom';

import { bootAppShell, exitOnUnhandledRejection } from './app-shell.mjs';
import { bootBodyKey, defaultBootBodies, jsonResponse } from './boot-fetch.mjs';
import { sessionPayload } from './studio_app_fixture.mjs';

exitOnUnhandledRejection();

// The boot bodies with s1 in the list, plus one saved session for any /sessions/<id>.
async function fetchStub(input) {
  const url = typeof input === 'string' ? input : input.url;
  const session = new URL(url, 'http://localhost').pathname.match(/^\/api\/v1\/sessions\/([^/]+)$/);
  if (session && session[1] !== 'similarity-trajectory')
    return jsonResponse(sessionPayload(session[1]));
  const key = bootBodyKey(url);
  const body = key && defaultBootBodies()[key];
  if (key === 'sessions')
    body.items = [{ id: 's1', filename: 's1.wav', timestamp: '2026-10-07T07:05:00Z' }];
  if (key) return jsonResponse(body);
  throw new Error(`shell_routes harness has no route for ${url}`);
}

// jsdom queues hashchange as a task, so each round yields to timers as well as to promises.
async function drain(rounds = 10) {
  for (let i = 0; i < rounds; i += 1) {
    await new Promise((r) => setTimeout(r, 0));
    await new Promise((r) => setImmediate(r));
  }
}

async function boot(hash) {
  const virtualConsole = new VirtualConsole();
  virtualConsole.on('jsdomError', (err) => process.stderr.write(`[jsdom] ${err.message}\n`));
  virtualConsole.on('error', (...args) =>
    process.stderr.write(`[console.error] ${args.map(String).join(' ')}\n`)
  );
  const dom = await bootAppShell({
    // An http origin: jsdom refuses history.replaceState on file: URLs.
    url: 'http://localhost/index.html#' + hash,
    virtualConsole,
    beforeParse(window) {
      window.fetch = fetchStub;
      window.EventSource = class {
        addEventListener() {}
        close() {}
      };
      // jsdom implements no media playback; the reading pauses its player when a session opens.
      window.HTMLMediaElement.prototype.pause = function () {};
    },
  });
  await drain();
  return { window: dom.window, doc: dom.window.document };
}

async function setHash(window, hash) {
  window.location.hash = hash;
  await drain();
}

const shown = (doc, id) => !doc.getElementById(id).classList.contains('hidden');

// The old routes open the pages that replaced them: #analyze/<id> and #studio/<id> boot into
// #recordings/<id> with that session, #home opens Practice, and a later old link becomes the new
// one without a history entry for the old hash.
async function legacyRouteRedirects() {
  const { window, doc } = await boot('analyze/s1');
  assert.strictEqual(window.location.hash, '#recordings/s1');
  assert.strictEqual(doc.getElementById('reading-name').textContent, 's1');
  const entries = window.history.length;
  await setHash(window, 'analyze');
  assert.strictEqual(window.location.hash, '#recordings');
  assert.strictEqual(
    window.history.length,
    entries + 1,
    'only the #analyze navigation adds an entry'
  );
  assert.ok(shown(doc, 'analyzer-view'), 'Recordings stays shown');
  await setHash(window, 'studio/s1');
  assert.strictEqual(window.location.hash, '#recordings/s1');
  assert.strictEqual(doc.getElementById('reading-name').textContent, 's1');
  await setHash(window, 'home');
  assert.strictEqual(window.location.hash, '#practice');
  assert.ok(shown(doc, 'practice-view'), '#home opens Practice');
  await setHash(window, 'home/recent');
  assert.strictEqual(window.location.hash, '#practice');
}

// A URL with no hash is Practice: the address is rewritten to #practice without a history entry,
// and Practice draws its transport, which only its own route check brings up.
async function bareUrlOpensPractice() {
  const { window, doc } = await boot('');
  assert.strictEqual(window.location.hash, '#practice');
  assert.strictEqual(window.history.length, 1, 'the rewrite adds no history entry');
  assert.ok(shown(doc, 'practice-view'), 'Practice is shown');
  const labels = [...doc.querySelectorAll('#practice-view button')].map(
    (b) => b.getAttribute('aria-label') || b.textContent.trim()
  );
  assert.ok(labels.includes('Start'), `Practice drew its Start button: ${labels.join(', ')}`);
}

function current(doc, selector) {
  return [...doc.querySelectorAll(selector)]
    .filter((node) => node.getAttribute('aria-current') === 'page')
    .map((node) => node.textContent.trim());
}

// On each route exactly one sidebar link and one tab are the current page; a sub-route keeps its
// page current. An unknown route shows Practice.
async function currentPage() {
  const { window, doc } = await boot('practice');
  const expected = [
    ['practice', 'Practice', 'practice-view'],
    ['recordings', 'Recordings', 'analyzer-view'],
    ['recordings/s1', 'Recordings', 'analyzer-view'],
    ['progress', 'Progress', 'progress-view'],
    ['settings', 'Settings', 'settings-view'],
  ];
  for (const [hash, name, view] of expected) {
    await setHash(window, hash);
    assert.deepStrictEqual(current(doc, '.va-sidebar a'), [name], `#${hash} in the sidebar`);
    assert.deepStrictEqual(current(doc, '.va-tabbar a'), [name], `#${hash} in the tab bar`);
    assert.ok(shown(doc, view), `#${hash} shows #${view}`);
  }
  assert.deepStrictEqual(
    [...doc.querySelectorAll('.va-sidebar__nav a')].map((a) => a.getAttribute('href')),
    ['#practice', '#recordings', '#progress', '#settings']
  );
  assert.strictEqual(doc.querySelector('.va-sidebar__help').getAttribute('href'), '/docs/');
  await setHash(window, 'nowhere');
  assert.deepStrictEqual(current(doc, '.va-sidebar a'), ['Practice']);
}

// A take in progress: the transport takes the tab bar's place on Practice only, from Start until
// the recap resolves, and the sidebar collapses to its icons (html[data-take]) from Start until
// Stop, so the recap has the expanded sidebar. Practice itself owns the flags (syncTransport), so
// the test flips them while on another page and reads them on return.
async function transportState() {
  const { window, doc } = await boot('recordings');
  const { shell } = window.vaTestModules;
  const tabs = doc.querySelector('body > nav.va-tabbar');
  shell.setTransport(true, true);
  assert.strictEqual(tabs.hidden, false, 'another page keeps its tab bar while the take runs');
  assert.ok(doc.documentElement.hasAttribute('data-take'), 'the sidebar collapses on every page');
  await setHash(window, 'progress');
  assert.strictEqual(tabs.hidden, false);
  shell.setTransport(false, false);
  assert.ok(!doc.documentElement.hasAttribute('data-take'));
  await setHash(window, 'practice');
  assert.strictEqual(tabs.hidden, false, 'an idle Practice shows the tab bar');
  shell.setTransport(true, true);
  assert.strictEqual(tabs.hidden, true, 'the transport replaces the tab bar on Practice');
  shell.setTransport(true, false);
  assert.strictEqual(tabs.hidden, true, "the recap's transport keeps the tab bar's place");
  assert.ok(!doc.documentElement.hasAttribute('data-take'), 'the sidebar expands for the recap');
  shell.setTransport(false, false);
  assert.strictEqual(tabs.hidden, false);
}

// The theme toggles (one in the sidebar, one in the phone header) are named for what they do
// next and flip the theme together.
async function themeToggle() {
  const { doc } = await boot('practice');
  const toggles = [...doc.querySelectorAll('button[aria-label^="Switch to"]')];
  assert.deepStrictEqual(
    toggles.map((t) => t.closest('.va-sidebar, .va-header').className.split(' ')[0]),
    ['va-sidebar', 'va-header']
  );
  const theme = () => doc.documentElement.getAttribute('data-theme');
  const labels = () => toggles.map((t) => t.getAttribute('aria-label'));
  assert.strictEqual(theme(), 'dark');
  assert.deepStrictEqual(labels(), ['Switch to light theme', 'Switch to light theme']);
  toggles[0].click();
  assert.strictEqual(theme(), 'light');
  assert.deepStrictEqual(labels(), ['Switch to dark theme', 'Switch to dark theme']);
  toggles[1].click();
  assert.strictEqual(theme(), 'dark');
}

// The Offline chips (sidebar and phone header) show while the browser reports no connection and
// ask the offline notice to open again when pressed. The notice itself is the browser build's
// (offline-notice.ts).
async function offlineChip() {
  const { window, doc } = await boot('practice');
  const chips = [...doc.querySelectorAll('.va-sidebar .va-chip, .va-header .va-chip')].filter(
    (node) => node.textContent === 'Offline'
  );
  assert.strictEqual(chips.length, 2);
  let online = true;
  Object.defineProperty(window.navigator, 'onLine', { get: () => online });
  assert.deepStrictEqual(
    chips.map((c) => c.hidden),
    [true, true]
  );
  online = false;
  window.dispatchEvent(new window.Event('offline'));
  assert.deepStrictEqual(
    chips.map((c) => c.hidden),
    [false, false]
  );
  assert.strictEqual(
    doc.querySelector('.va-notice--offline'),
    null,
    'the server build shows no offline notice'
  );
  let reopened = 0;
  window.addEventListener('va-offline-notice', () => {
    reopened += 1;
  });
  chips[0].click();
  chips[1].click();
  assert.strictEqual(reopened, 2);
  online = true;
  window.dispatchEvent(new window.Event('online'));
  assert.deepStrictEqual(
    chips.map((c) => c.hidden),
    [true, true]
  );
}

// The phone header's Back state: a back button reading the page it returns to, a title and up to
// two trailing actions; the Running state shows what Practice puts in the slot. Clearing either
// returns the header to the page's own state.
async function headerStates() {
  const { window, doc } = await boot('recordings/s1');
  const { shell } = window.vaTestModules;
  const top = doc.querySelector('body > header.va-header');
  let backs = 0;
  const extra = (label) => Object.assign(doc.createElement('button'), { textContent: label });
  shell.setBack({
    label: 'Recordings',
    title: 's1.wav',
    onBack: () => {
      backs += 1;
    },
    actions: [extra('Add recording'), extra('More'), extra('Third')],
  });
  assert.strictEqual(top.dataset.state, 'back');
  const back = top.querySelector('.va-header__back');
  assert.strictEqual(back.hidden, false);
  assert.strictEqual(back.getAttribute('aria-label'), 'Back to Recordings');
  assert.strictEqual(back.textContent, 'Recordings');
  assert.strictEqual(top.querySelector('.va-header__title').textContent, 's1.wav');
  assert.deepStrictEqual(
    [...top.querySelectorAll('.va-header__actions button')].map((b) => b.textContent),
    ['Add recording', 'More'],
    'two trailing actions at most'
  );
  back.click();
  assert.strictEqual(backs, 1);
  shell.setHeaderSlot(extra('Free practice'));
  assert.strictEqual(top.dataset.state, 'running', 'a running take wins over Back');
  assert.strictEqual(top.querySelector('.va-header__slot').textContent, 'Free practice');
  shell.setHeaderSlot(null);
  shell.setBack(null);
  assert.strictEqual(top.dataset.state, 'rest');
  assert.strictEqual(back.hidden, true);
}

// A page chosen from the sidebar or the tab bar opens at its top, also over the place the library
// keeps for Back, and the current page's own link returns to it. The page left keeps its place
// until the new one shows, because the browser returns Back there; Back itself scrolls nothing.
async function pagesOpenAtTheTop() {
  const { window, doc } = await boot('settings');
  let scrollY = 1500;
  const from = [];
  Object.defineProperty(window, 'scrollY', { get: () => scrollY });
  window.scrollTo = ({ top, behavior }) => {
    assert.strictEqual(behavior, 'instant');
    from.push(window.location.hash);
    scrollY = top;
  };
  const press = async (selector, options = {}) => {
    const link = doc.querySelector(selector);
    link.focus();
    link.dispatchEvent(
      new window.MouseEvent('click', { bubbles: true, cancelable: true, ...options })
    );
    await drain();
    return link;
  };
  await press('.va-tabbar [data-route="recordings"]');
  assert.strictEqual(window.location.hash, '#recordings');
  assert.strictEqual(scrollY, 0, 'the tab bar opens Recordings at its top');
  assert.ok(!from.includes('#settings'), 'Settings keeps its place for Back');

  scrollY = 900;
  const library = doc.getElementById('studio-library');
  library.scrollTop = 4000;
  await press('.va-sidebar__nav [data-route="recordings"]');
  assert.deepStrictEqual([scrollY, library.scrollTop], [0, 0], "the current page's link");

  scrollY = 900;
  doc.querySelector('[data-session-id="s1"] .va-row__main').click();
  await drain();
  assert.strictEqual(window.location.hash, '#recordings/s1');
  const link = await press('.va-tabbar [data-route="recordings"]');
  assert.strictEqual(scrollY, 0, 'a reading left by the tab bar opens the list at its top');
  assert.strictEqual(doc.activeElement, link, 'focus stays on the pressed link');

  scrollY = 700;
  await press('.va-tabbar [data-route="settings"]', { ctrlKey: true });
  await setHash(window, 'practice');
  assert.strictEqual(scrollY, 700, 'a link opened in a new tab scrolls nothing here');
  window.history.back();
  await drain();
  assert.strictEqual(scrollY, 700, 'Back leaves the scroll to the browser');
}

const CASES = {
  'pages-open-at-the-top': pagesOpenAtTheTop,
  'header-states': headerStates,
  'legacy-route-redirects': legacyRouteRedirects,
  'bare-url-opens-practice': bareUrlOpensPractice,
  'current-page': currentPage,
  'transport-state': transportState,
  'theme-toggle': themeToggle,
  'offline-chip': offlineChip,
};

const name = process.argv[2];
if (!CASES[name]) {
  process.stderr.write(`usage: node shell_routes.mjs <${Object.keys(CASES).join('|')}>\n`);
  process.exit(2);
}
CASES[name]()
  .then(() => {
    process.stdout.write('OK\n');
    process.exit(0);
  })
  .catch((err) => {
    process.stderr.write(`harness failed: ${err.stack || err.message}\n`);
    process.exit(1);
  });
