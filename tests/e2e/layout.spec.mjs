// Layout behaviour that depends on the compiled stylesheet, which jsdom cannot apply: the
// Practice blind-mode veil, the footer on Practice, the sticky top rail, the rail at phone
// width, keyboard access to Home's upload control, and the phone layout of every route. Runs
// against the assembled browser release (see README.md).
import { expect, test } from '@playwright/test';
import { fakeMicrophone } from './browsers.mjs';
import { agreeToRuntimeDownload, assembleRelease, chooseGoalIfAsked, loggedTakeSeconds, site } from './releases.mjs';
import { importBackup, reportBackup, silentWav, skipWithoutFileSystem } from './seed.mjs';

// A Practice take in the phone layout tests below needs a fake microphone.
test.use({ baseURL: process.env.E2E_ORIGIN, launchOptions: fakeMicrophone() });

async function openPractice(page) {
  await page.goto('/#practice');
  await chooseGoalIfAsked(page);
  await expect(page.locator('#practice-view main')).toBeVisible();
}

test('blind feedback hides the live trace and session scores, and guide shows them again', async ({ page }) => {
  await skipWithoutFileSystem(page);
  await openPractice(page);
  const trace = page.locator('#practice-view section[data-block="trace"]');
  const scores = page.locator('#practice-view .session-cells');
  await page.getByRole('button', { name: 'Guide', exact: true }).click();
  await expect(trace).toBeVisible();
  await expect(scores).toBeVisible();

  await page.getByRole('button', { name: 'Blind', exact: true }).click();
  await expect(trace).toBeHidden();
  await expect(scores).toBeHidden();

  await page.getByRole('button', { name: 'Guide', exact: true }).click();
  await expect(trace).toBeVisible();
  await expect(scores).toBeVisible();
});

test('the footer is hidden on Practice and shown on Home', async ({ page }) => {
  const footer = page.locator('body > footer');
  await openPractice(page);
  await expect(footer).toBeHidden();
  await page.goto('/#home');
  await expect(page.locator('#home-view')).toBeVisible();
  await expect(footer).toBeVisible();
});

test('the top rail stays at the top of the viewport while the page scrolls', async ({ page }) => {
  await skipWithoutFileSystem(page);
  await page.setViewportSize({ width: 1280, height: 360 });
  await page.goto('/#home');
  await expect(page.locator('#home-view [data-block="recordings"]')).toBeVisible();
  await page.mouse.wheel(0, 400);
  await expect.poll(() => page.evaluate(() => window.scrollY)).toBeGreaterThan(0);
  const top = await page.locator('header.va-rail').evaluate(rail => rail.getBoundingClientRect().top);
  expect(top).toBe(0);
});

// Runs in every engine, WebKit included: it needs no application store.
test('at phone width the rail fits one row without scrolling the page sideways', async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 740 });
  await page.goto('/#home');
  await expect(page.locator('#home-view')).toBeVisible();
  const rail = page.locator('header.va-rail');
  const box = await rail.boundingBox();
  expect(box.height).toBe(64);
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow).toBe(0);
  // Every rail control is inside the viewport.
  for (const control of await rail.locator('a, button').all()) {
    if (!(await control.isVisible())) continue;
    const { x, width } = await control.boundingBox();
    expect(x).toBeGreaterThanOrEqual(0);
    expect(x + width).toBeLessThanOrEqual(375);
  }
  // With the wordmark and the mark folded away, the icon-only actions keep their names.
  await expect(rail.getByRole('button', { name: 'Customize' })).toBeVisible();
  await expect(rail.getByRole('link', { name: 'Help', exact: true })).toBeVisible();
});

test('the page follows the text size set in the browser', async ({ page, browserName }) => {
  test.skip(browserName !== 'chromium', 'Only Chromium lets a test change the default text size');
  const devtools = await page.context().newCDPSession(page);
  await devtools.send('Page.setFontSizes', { fontSizes: { standard: 20 } });
  await page.goto('/#home');
  const home = page.locator('header.va-rail nav').getByRole('link', { name: 'Home', exact: true });
  // The rail's links are 0.9rem.
  expect(await home.evaluate(link => parseFloat(getComputedStyle(link).fontSize))).toBeCloseTo(18);
});

// A larger text size widens the full rail, so it compacts at wider windows too (#721).
test('at tablet width and 125% text the rail shows every control without scrolling', async ({ page }) => {
  for (const width of [700, 768]) {
    await page.setViewportSize({ width, height: 740 });
    await page.goto('/#home');
    await page.addStyleTag({ content: ':root { font-size: 125% !important; }' });
    const rail = page.locator('header.va-rail');
    const inner = rail.locator('.va-rail-inner');
    expect(await inner.evaluate(node => node.scrollWidth - node.clientWidth), `${width} px`).toBe(0);
    const controls = [
      ['Customize', rail.getByRole('button', { name: 'Customize' })],
      ['Help', rail.getByRole('link', { name: 'Help', exact: true })],
      ['theme toggle', rail.getByRole('button', { name: 'Toggle light or dark theme' })],
    ];
    for (const [name, control] of controls) {
      const { x, width: controlWidth } = await control.boundingBox();
      expect(x + controlWidth, `${name} at ${width} px`).toBeLessThanOrEqual(width);
    }
  }
});

// At phone width the rail scrolls sideways, so it clips its content at its scrollport. The bar
// under the current route must be drawn inside it, or the route is not marked (#474).
test('at phone width the current route indicator is drawn inside the rail', async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 740 });
  for (const [hash, name] of [['#home', 'Home'], ['#analyze', 'Studio'], ['#practice', 'Practice']]) for (const textSize of [100, 125]) {
    await page.goto(`/${hash}`);
    await page.addStyleTag({ content: `:root { font-size: ${textSize}% !important; }` });
    const link = page.locator('header.va-rail nav').getByRole('link', { name, exact: true });
    await expect(link).toHaveClass(/\bactive\b/);
    const { indicatorBottom, scrollportBottom } = await link.evaluate(anchor => {
      const scroller = anchor.closest('.va-rail-inner');
      const indicator = getComputedStyle(anchor, '::after');
      return {
        indicatorBottom: anchor.getBoundingClientRect().bottom - parseFloat(indicator.bottom),
        scrollportBottom: scroller.getBoundingClientRect().top + scroller.clientHeight,
      };
    });
    expect(indicatorBottom, `${name} at ${textSize}% text`).toBeLessThanOrEqual(scrollportBottom);
  }
});

test('at phone width a running analysis shows its status and Cancel, and the rail does not overflow', async ({ page }) => {
  await skipWithoutFileSystem(page);
  await page.setViewportSize({ width: 375, height: 740 });
  await page.goto('/#analyze');
  // Holding the runtime package's lock keeps the analysis waiting for its runtime. A route
  // cannot hold the download instead: Firefox does not route the service worker's requests.
  const { runtimeId } = await (await page.request.get('/release.json')).json();
  await page.evaluate(name => new Promise(granted => {
    void navigator.locks.request(name, () => { granted(); return new Promise(() => {}); });
  }), `vocal-package:${runtimeId}`);
  await page.locator('#file-input').setInputFiles(silentWav());
  await page.getByRole('button', { name: 'Download and analyze' }).click();
  const status = page.locator('#status-text');
  await expect(status).toHaveText('Analyzing the recording…');
  const cancel = page.getByRole('button', { name: 'Cancel analysis' });
  for (const control of [status, cancel]) {
    await expect(control).toBeInViewport({ ratio: 1 });
    const { x, width } = await control.boundingBox();
    expect(x).toBeGreaterThanOrEqual(0);
    expect(x + width).toBeLessThanOrEqual(375);
  }
  expect((await page.locator('header.va-rail').boundingBox()).height).toBe(64);
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow).toBe(0);
});

test('Tab reaches the Home upload control, which shows a focus ring and opens the picker on Enter', async ({ page }) => {
  await skipWithoutFileSystem(page);
  await page.goto('/#home');
  const upload = page.getByLabel('Upload recordings');
  const ring = () => upload.evaluate(input => getComputedStyle(input.closest('label')).outlineStyle);
  // A mouse click opens the picker without leaving a keyboard focus ring behind.
  const clicked = page.waitForEvent('filechooser');
  await page.getByText('Upload recordings').click();
  await clicked;
  expect(await ring()).toBe('none');
  // Waiting for a file chooser turns on Chromium's interception of the picker. On a busy
  // machine a key press sent at the same moment can reach the page first, and the picker
  // then opens unintercepted and no event arrives. The wait starts before the focus steps,
  // whose round trips to the page complete after interception is on.
  const chooser = page.waitForEvent('filechooser');
  // A fresh profile has no recordings, so the upload control is the first focusable
  // element after the hero heading.
  const heading = page.locator('#home-view [data-block="hero"] h1');
  await heading.click();
  await page.keyboard.press('Tab');
  await expect(upload).toBeFocused();
  expect(await ring()).not.toBe('none');
  await page.keyboard.press('Enter');
  expect((await chooser).isMultiple()).toBe(true);
});

test('at phone width the Home trend chart labels are at least 11 px', async ({ page }) => {
  await skipWithoutFileSystem(page);
  await page.setViewportSize({ width: 375, height: 740 });
  await importBackup(page, '/', reportBackup(['2026-09-01T00:00:00Z', '2026-09-10T00:00:00Z', '2026-09-20T00:00:00Z']));
  await page.evaluate(() => { location.hash = '#home'; });
  const chart = page.locator('#home-view svg[aria-label$="trend"]');
  await expect(chart).toBeVisible();
  // The chart is redrawn at its rendered width after layout, so the size is polled.
  const smallestLabel = () => chart.evaluate(svg => Math.min(...[...svg.querySelectorAll('text')]
    .map(text => parseFloat(getComputedStyle(text).fontSize) * text.getScreenCTM().a)));
  await expect.poll(smallestLabel).toBeGreaterThanOrEqual(11);
  expect(await chart.locator('text').count()).toBeGreaterThan(0);
});

// Every route at phone widths (#680): Home, the Studio library, a Studio report, Practice idle,
// running and at its recap, and Settings, at 375 and 390 px in both themes, with every route but
// the Studio library also at 125% text size, and Home, Practice running and Settings at 200% (the
// other routes overflow at 200%: #888). In each state:
// - the page does not scroll sideways;
// - each primary action is inside the viewport and, scrolled to the middle of the viewport, is
//   the element under its own centre rather than a sticky bar;
// - the sticky bars stack from the top of the viewport without gaps or overlap;
// - no control reaches into the side padding of the page's <main>;
// - no text is cut off by its own box or by an ancestor that hides overflow;
// - Tab reaches every visible control.
// A failure lists every problem of the test by text size and element.
test.describe('phone layout of every route', () => {
  // Opening a saved report and starting a take run on the stand-in Pyodide loader of this
  // release's fixture runtime (release-fixture.mjs).
  let server;
  test.beforeAll(async () => { server = await site(await assembleRelease({ pyodide: true })); });
  test.afterAll(async () => { await server?.close(); });

  const HEIGHTS = { 375: 667, 390: 844 };

  // At phone width the rail drops its Home mark; the Home link beside it leads to the same place.
  const rail = page => {
    const header = page.locator('header.va-rail');
    return [
      ...['Home', 'Studio', 'Practice', 'Help', 'Settings'].map(name => [`rail ${name}`, header.getByRole('link', { name, exact: true })]),
      ['rail theme toggle', header.getByRole('button', { name: 'Toggle light or dark theme' })],
    ];
  };
  const button = (page, name) => [`${name} button`, page.getByRole('button', { name, exact: true })];
  const link = (page, name) => [`${name} link`, page.getByRole('link', { name, exact: true })];

  async function openPracticeTake(page) {
    await page.goto(`${server.url}#practice`);
    await chooseGoalIfAsked(page);
    const start = page.getByRole('button', { name: 'Start', exact: true });
    await expect(start).toBeEnabled();
    await start.click();
    const listening = page.getByText('Listening…');
    await agreeToRuntimeDownload(page, 'start', listening);
    await expect(listening).toBeVisible();
  }

  const routes = [
    {
      name: 'Home',
      textSizes: [100, 125, 200],
      async open(page) {
        await page.goto(`${server.url}#home`);
        await expect(page.locator('#home-view svg[aria-label$="trend"]')).toBeVisible();
      },
      actions: page => [
        link(page, 'Hear your progress'),
        ['Upload recordings control', page.locator('#home-view [data-block="hero"] label')],
        link(page, 'Start practice'),
        link(page, 'Practice this'),
        ['first Open in Studio button', page.getByRole('button', { name: 'Open in Studio' }).first()],
      ],
    },
    {
      name: 'Studio library',
      textSizes: [100],
      async open(page) {
        await page.goto(`${server.url}#analyze`);
        await expect(page.getByRole('complementary', { name: 'Recording library' }).getByRole('listitem')).toHaveCount(3);
      },
      actions: page => [
        button(page, 'Upload audio file'),
        button(page, 'Compare A/B'),
        ['take-1.wav row', page.getByRole('button', { name: /^take-1\.wav / })],
        button(page, 'Delete take-1.wav'),
      ],
    },
    {
      name: 'Studio report',
      textSizes: [100, 125],
      async open(page) {
        await page.goto(`${server.url}#analyze/take-3`);
        const loaded = page.locator('#status-text').filter({ hasText: 'take-3.wav - loaded from history' });
        await agreeToRuntimeDownload(page, 'open', loaded);
        await expect(loaded).toBeVisible();
        await expect(page.locator('#vowel-space-host svg')).toBeVisible();
        // The metric cards sit in the closed "All metrics" disclosure; open it to include them.
        await page.locator('#studio-all-metrics > summary').click();
        await expect(page.locator('#studio-bays .cell').first()).toBeVisible();
      },
      actions: page => [
        button(page, 'Close this recording — back to the library'),
        button(page, 'Play or pause'),
        ['seek bar', page.getByRole('slider', { name: 'Seek within recording' })],
        ['speed button', page.locator('#speed-btn')],
        ['All metrics disclosure', page.locator('#studio-all-metrics > summary')],
      ],
    },
    {
      name: 'Practice idle',
      textSizes: [100, 125],
      async open(page) {
        await page.goto(`${server.url}#practice`);
        await chooseGoalIfAsked(page);
        await expect(page.getByRole('button', { name: 'Start', exact: true })).toBeEnabled();
      },
      actions: page => [
        button(page, 'Start'),
        ['Exercise picker', page.getByRole('combobox', { name: 'Exercise' })],
        ...['Pitch', 'Resonance', 'Both', 'Guide', 'Glance', 'Blind'].map(name => button(page, name)),
      ],
    },
    {
      name: 'Practice running',
      textSizes: [100, 125, 200],
      open: openPracticeTake,
      actions: page => [
        button(page, 'Stop'),
        ...['Pitch', 'Resonance', 'Both', 'Guide', 'Glance', 'Blind'].map(name => button(page, name)),
      ],
    },
    {
      name: 'Practice recap',
      textSizes: [100, 125],
      async open(page) {
        await openPracticeTake(page);
        // A take shorter than one second of audio is not kept.
        await expect.poll(() => loggedTakeSeconds(page)).toBeGreaterThanOrEqual(2);
        await page.getByRole('button', { name: 'Stop', exact: true }).click();
        await expect(page.getByText('Take recap')).toBeVisible();
      },
      actions: page => [
        ...[1, 2, 3, 4, 5].map(n => button(page, `${n} of 5`)),
        button(page, 'Discard'),
        ['Exercise picker', page.getByRole('combobox', { name: 'Exercise' })],
      ],
    },
    {
      name: 'Settings',
      textSizes: [100, 125, 200],
      async open(page) {
        await page.goto(`${server.url}#settings`);
        await expect(page.getByRole('button', { name: 'Export backup' })).toBeVisible();
      },
      actions: page => [
        ['Base profile picker', page.getByRole('combobox', { name: 'Base profile' })],
        button(page, 'Export backup'),
        button(page, 'Import backup'),
        button(page, 'Reset to defaults'),
        button(page, 'Save changes'),
      ],
    },
  ];

  // Gives the page `e2eName`, which names an element in a problem: its tag, id and accessible
  // label or text.
  const defineElementNames = page => page.evaluate(() => {
    window.e2eName = node => `${node.tagName.toLowerCase()}${node.id ? `#${node.id}` : ''}`
      + ` "${(node.getAttribute('aria-label') ?? node.textContent).trim().replace(/\s+/g, ' ').slice(0, 40)}"`;
  });

  // Scrolls the action to the middle of the viewport and names what is wrong with its placement.
  const placementProblems = action => action.evaluate(element => {
    const name = window.e2eName;
    // Only the page scrolls, and only vertically: scrolling the action into view could also scroll
    // a sideways-scrolling bar or the page and hide where it rests.
    const start = element.getBoundingClientRect();
    window.scrollBy({ top: start.top + start.height / 2 - window.innerHeight / 2, behavior: 'instant' });
    const box = element.getBoundingClientRect();
    const width = document.documentElement.clientWidth;
    const problems = [];
    if (box.left < 0 || box.right > width) problems.push(`spans ${Math.round(box.left)} to ${Math.round(box.right)} px of a ${width} px viewport`);
    const hit = document.elementFromPoint(box.left + box.width / 2, box.top + box.height / 2);
    if (hit && !element.contains(hit)) {
      let cover = hit;
      while (cover.parentElement && !['sticky', 'fixed'].includes(getComputedStyle(cover).position)) cover = cover.parentElement;
      problems.push(`is covered by ${name(cover === document.documentElement ? hit : cover)}`);
    }
    return problems;
  });

  // Problems measured in the page as it is laid out: sideways scrolling, sticky bars that do not
  // stack under each other, and cut-off text.
  const pageProblems = page => page.evaluate(() => {
    const name = window.e2eName;
    const visible = node => node.checkVisibility({ visibilityProperty: true, contentVisibilityAuto: true });
    const problems = [];
    const root = document.documentElement;
    if (root.scrollWidth > root.clientWidth) {
      // Name the elements that stick out of a parent that fits.
      const outside = node => node.getBoundingClientRect().right > root.clientWidth + 1;
      const culprits = [...document.body.querySelectorAll('*')].filter(node => outside(node) && !outside(node.parentElement)).map(name);
      problems.push(`the page scrolls sideways by ${root.scrollWidth - root.clientWidth} px; past its right edge: ${culprits.join(', ')}`);
    }

    // Halfway down the page every sticky bar is stuck; each starts where the one above it ends.
    window.scrollTo({ top: (root.scrollHeight - window.innerHeight) / 2, behavior: 'instant' });
    const bars = [...document.body.querySelectorAll('*')]
      .filter(node => getComputedStyle(node).position === 'sticky' && visible(node) && node.getBoundingClientRect().height > 0)
      .map(node => ({ node, box: node.getBoundingClientRect() }))
      .sort((a, b) => a.box.top - b.box.top);
    let edge = 0;
    let above = 'the top of the viewport';
    for (const { node, box } of bars) {
      if (Math.abs(box.top - edge) > 1) problems.push(`${name(node)} is stuck at ${Math.round(box.top)} px, not at ${Math.round(edge)} px under ${above}`);
      edge = box.bottom;
      above = name(node);
    }

    // Controls that reach into the side padding of the page's <main>, the gutter every block keeps.
    for (const main of document.body.querySelectorAll('main')) {
      if (!visible(main)) continue;
      const box = main.getBoundingClientRect();
      const style = getComputedStyle(main);
      const left = box.left + parseFloat(style.paddingLeft);
      const right = box.right - parseFloat(style.paddingRight);
      for (const control of main.querySelectorAll('a[href], button, input:not([type="hidden"]), select, summary')) {
        if (!visible(control)) continue;
        const { left: start, right: end, width } = control.getBoundingClientRect();
        if (width > 1 && (start < left - 1 || end > right + 1)) problems.push(`${name(control)} spans ${Math.round(start)} to ${Math.round(end)} px, outside the ${Math.round(left)} to ${Math.round(right)} px gutter`);
      }
    }

    // Text that its own box or an ancestor that hides overflow cuts off. Visually hidden text
    // (a 1 px box) is meant for screen readers only.
    const clips = node => ['hidden', 'clip'].includes(getComputedStyle(node).overflowX);
    for (const node of document.body.querySelectorAll('*')) {
      if (node.closest('svg') || !visible(node)) continue;
      if (![...node.childNodes].some(child => child.nodeType === Node.TEXT_NODE && child.textContent.trim())) continue;
      let ancestor = node;
      let screenReaderOnly = false;
      for (; ancestor; ancestor = ancestor.parentElement) if (ancestor.getBoundingClientRect().width <= 1 && clips(ancestor)) screenReaderOnly = true;
      if (screenReaderOnly) continue;
      if (clips(node) && node.scrollWidth > node.clientWidth + 1) {
        problems.push(`${name(node)} is cut off: ${node.scrollWidth} px of text in ${node.clientWidth} px`);
        continue;
      }
      const range = document.createRange();
      range.selectNodeContents(node);
      const text = range.getBoundingClientRect();
      for (ancestor = node.parentElement; ancestor && ancestor !== document.body; ancestor = ancestor.parentElement) {
        if (!clips(ancestor)) continue;
        const box = ancestor.getBoundingClientRect();
        if (text.left < box.left - 1 || text.right > box.right + 1) {
          problems.push(`${name(node)} is cut off by ${name(ancestor)}`);
          break;
        }
      }
    }
    return problems;
  });

  // Presses Tab until focus has visited every visible, enabled control and names those it never
  // reached. A radio group is one stop: its checked radio, or its first one when none is checked.
  async function unreachedControls(page) {
    const count = await page.evaluate(() => {
      const candidates = document.body.querySelectorAll('a[href], button, input:not([type="hidden"]), select, textarea, summary, audio[controls], video[controls], [tabindex]');
      const group = node => [...(node.form ?? document).querySelectorAll(`input[type="radio"][name="${CSS.escape(node.name)}"]`)];
      const radioStop = node => { const radios = group(node); return radios.find(radio => radio.checked) ?? radios[0]; };
      window.e2eControls = [...candidates].filter(node => node.tabIndex >= 0 && !node.disabled && !node.closest('[inert]')
        && node.checkVisibility({ visibilityProperty: true, contentVisibilityAuto: true })
        && !(node.type === 'radio' && node.name && radioStop(node) !== node));
      if (!window.e2eReached) document.addEventListener('focusin', event => window.e2eReached.add(event.target), true);
      window.e2eReached = new Set();
      // Tab starts from the first control. From the end of the page, Firefox moves focus into the
      // browser's own interface and does not come back.
      window.e2eControls[0].focus();
      return window.e2eControls.length;
    });
    // Native media controls take several stops each.
    for (let press = 0; press < count * 3 + 10; press += 1) {
      await page.keyboard.press('Tab');
      if (await page.evaluate(() => window.e2eControls.every(control => window.e2eReached.has(control)))) break;
    }
    return page.evaluate(() => window.e2eControls.filter(control => !window.e2eReached.has(control)).map(window.e2eName));
  }

  for (const route of routes) {
    for (const width of [375, 390]) {
      for (const colorScheme of ['light', 'dark']) {
        test.describe(() => {
          test.use({ colorScheme, viewport: { width, height: HEIGHTS[width] } });

          test(`${route.name} at ${width} px in the ${colorScheme} theme`, async ({ page }) => {
            await skipWithoutFileSystem(page, server.url);
            // Playwright's Firefox does not carry the emulated color scheme into this release's
            // cross-origin isolated pages, so the theme is also chosen as the theme toggle does.
            await page.evaluate(theme => { localStorage.setItem('va-theme', theme); }, colorScheme);
            await page.reload();
            // Three takes 19 days apart: enough for Home's trend and "Hear your progress".
            await importBackup(page, server.url, reportBackup(['2026-09-01T00:00:00Z', '2026-09-10T00:00:00Z', '2026-09-20T00:00:00Z']));
            await route.open(page);
            await expect(page.locator('html')).toHaveAttribute('data-theme', colorScheme);
            await defineElementNames(page);
            const problems = [];
            for (const textSize of route.textSizes) {
              if (textSize !== 100) await page.addStyleTag({ content: `:root { font-size: ${textSize}% !important; }` });
              const at = `${textSize}% text:`;
              for (const [label, action] of [...rail(page), ...route.actions(page)]) {
                if (!(await action.isVisible())) problems.push(`${at} ${label} is not visible`);
                else for (const problem of await placementProblems(action)) problems.push(`${at} ${label} ${problem}`);
              }
              for (const problem of await pageProblems(page)) problems.push(`${at} ${problem}`);
              for (const control of await unreachedControls(page)) problems.push(`${at} Tab never reaches ${control}`);
            }
            expect(problems, `${route.name} at ${width} px, ${colorScheme} theme`).toEqual([]);
          });
        });
      }
    }
  }
});
