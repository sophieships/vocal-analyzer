// The phone layout of every route, which depends on the compiled stylesheet that jsdom cannot
// apply. Runs against the assembled browser release (see README.md); layout.spec.mjs holds the
// other layout tests.
import { expect, test } from './fixtures.mjs';
import { fakeMicrophone } from './browsers.mjs';
import { agreeToRuntimeDownload, assembleRelease, chooseFeminineReference, loggedTakeSeconds, site } from './releases.mjs';
import { homeStandingsProblems } from './phone-home.mjs';
import { hiddenUnderTabBar, scrollToTop, shell, shellControlProblems } from './phone-shell.mjs';
import { importBackup, openSettingsSection, reportBackup, skipWithoutFileSystem } from './seed.mjs';

// A Practice take in the tests below needs a fake microphone.
test.use({ baseURL: process.env.E2E_ORIGIN, launchOptions: fakeMicrophone() });

// Every route at phone widths (#680): Home, the Studio library, a Studio report, Practice idle,
// running and at its recap, and Settings, at 375 and 390 px in both themes, at 100, 125 and 200%
// text size. In each state:
// - the page does not scroll sideways;
// - each primary action is inside the viewport and, scrolled to the middle of the viewport, is
//   the element under its own centre rather than a sticky bar;
// - the sticky bars stack from the top of the viewport without gaps or overlap;
// - no control reaches into the side padding of the page's <main>;
// - no text is cut off by its own box or by an ancestor that hides overflow;
// - Tab reaches every visible control;
// - every control of the shell (header and tab bar) is at least 44 x 44 px and inside the
//   viewport, and scrolled to the end, the page's last content sits above the tab bar.
// A failure lists every problem of the test by text size and element.
test.describe('phone layout of every route', () => {
  // Opening a saved report and starting a take run on the stand-in Pyodide loader of this
  // release's fixture runtime (release-fixture.mjs).
  let server;
  // A voiced take, so the recap offers Save.
  test.beforeAll(async () => { server = await site(await assembleRelease({ pyodide: true, voiced: true })); });
  test.afterAll(async () => { await server?.close(); });

  const HEIGHTS = { 375: 667, 390: 844 };

  const button = (page, name) => [`${name} button`, page.getByRole('button', { name, exact: true })];
  const link = (page, name) => [`${name} link`, page.getByRole('link', { name, exact: true })];

  async function openPracticeTake(page) {
    await page.goto(`${server.url}#practice`);
    await chooseFeminineReference(page);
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
        // A fresh profile tracks only, with no bands; the feminine reference profile gives the
        // standings their bands and the provenance caption its Change link.
        await page.goto(`${server.url}#practice`);
        await chooseFeminineReference(page);
        await page.goto(`${server.url}#home`);
        await expect(page.locator('#home-view .va-trend-chart')).toBeVisible();
        await expect(page.locator('#home-view .va-provenance a[href="#settings"]')).toBeVisible();
      },
      actions: page => [
        button(page, 'Customize'),
        link(page, 'Change'),
        ['Reference ranges switch', page.getByRole('switch', { name: 'Reference ranges on Home' })],
        ...['Pitch', 'Resonance', 'Expressiveness', '30 days', '90 days', 'All'].map(name =>
          [`${name} trend control`, page.locator('#home-view .va-trend').getByRole('button', { name, exact: true })]),
        ['trend compare link', page.locator('#home-view .va-trend__compare')],
        button(page, 'Add recordings'),
        ['first recording row', page.locator('#home-view [data-block="recordings"] .va-row__main').first()],
        ['first row ⋯', page.locator('#home-view [data-block="recordings"] .va-row__end').first()],
      ],
      problems: homeStandingsProblems,
    },
    {
      name: 'Studio library',
      textSizes: [100, 125, 200],
      async open(page) {
        await page.goto(`${server.url}#studio`);
        await expect(page.getByRole('region', { name: 'Library' }).getByRole('listitem')).toHaveCount(3);
      },
      actions: page => [
        button(page, 'Add recording'),
        ['Search field', page.getByRole('searchbox', { name: 'Search recordings' })],
        ...['All', 'Recordings', 'Practice'].map(name => [`${name} filter`, page.locator('#studio-library').getByRole('button', { name, exact: true })]),
        button(page, 'Compare'),
        ['take-1.wav row', page.getByRole('button', { name: /^take-1\.wav / })],
        button(page, 'More actions for take-1.wav'),
      ],
    },
    {
      name: 'Studio report',
      textSizes: [100, 125, 200],
      // The header shows Back to the library while a reading is the page.
      header: 'back',
      async open(page) {
        await page.goto(`${server.url}#studio/take-3`);
        const loaded = page.locator('#status-text').filter({ hasText: 'take-3.wav - loaded from history' });
        await agreeToRuntimeDownload(page, 'open', loaded);
        await expect(loaded).toBeVisible();
        // The metric cards and vowel charts sit in families "Everything measured" opens; open them all
        // to include them.
        await page.getByRole('button', { name: 'Show everything' }).click();
        await expect(page.locator('#studio-bays .cell').first()).toBeVisible();
        await expect(page.locator('#vowel-space-host svg')).toBeVisible();
      },
      actions: page => [
        button(page, 'Close this recording — back to the library'),
        button(page, 'Play or pause'),
        ['seek bar', page.getByRole('slider', { name: 'Seek within recording' })],
        ['speed button', page.locator('#speed-btn')],
        button(page, 'Show everything'),
        ['Reference ranges switch', page.getByRole('switch', { name: 'Reference ranges' })],
        ['Edit bands link', page.getByRole('link', { name: 'Edit bands' })],
      ],
    },
    {
      name: 'Practice idle',
      textSizes: [100, 125, 200],
      async open(page) {
        await page.goto(`${server.url}#practice`);
        await chooseFeminineReference(page);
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
      textSizes: [100, 125, 200],
      async open(page) {
        await openPracticeTake(page);
        // A take shorter than one second of audio is not kept.
        await expect.poll(() => loggedTakeSeconds(page)).toBeGreaterThanOrEqual(2);
        await page.getByRole('button', { name: 'Stop', exact: true }).click();
        await expect(page.getByText('Take recap')).toBeVisible();
      },
      // Each rating is a visually hidden radio; its label is the dot a finger presses.
      actions: page => [
        ...[1, 2, 3, 4, 5].map(n => [`${n} of 5 rating`, page.locator('label', { has: page.getByRole('radio', { name: ['1 of 5, not yet', '2 of 5', '3 of 5', '4 of 5', '5 of 5, close'][n - 1], exact: true }) })]),
        button(page, 'Show results'),
        button(page, 'Skip rating'),
        button(page, 'Discard'),
        button(page, 'Save and analyze'),
        ['Exercise picker', page.getByRole('combobox', { name: 'Exercise' })],
      ],
      // Save grows with its label, and at 200% text, where Discard and Save cannot share a row,
      // the row wraps (#968).
      async problems(page, textSize) {
        const save = page.getByRole('button', { name: 'Save and analyze', exact: true });
        const problems = [];
        if (await save.evaluate(node => node.scrollWidth > node.clientWidth || node.scrollHeight > node.clientHeight)) {
          problems.push('the Save and analyze label overflows its button');
        }
        const discard = await page.getByRole('button', { name: 'Discard', exact: true }).boundingBox();
        if (textSize === 200 && (await save.boundingBox()).y < discard.y + discard.height) {
          problems.push('the recap actions do not wrap: Save and analyze shares a row with Discard');
        }
        return problems;
      },
    },
    {
      name: 'Settings',
      textSizes: [100, 125, 200],
      async open(page) {
        await page.goto(`${server.url}#settings`);
        await openSettingsSection(page, 'Storage and backup');
        await expect(page.getByRole('button', { name: 'Export backup' })).toBeVisible();
        // The imported backup chose no goal, so the band editors appear once a profile is picked.
        await page.getByRole('radio', { name: 'Feminine reference' }).click();
        await expect(page.getByRole('slider', { name: 'Pitch band, low edge' })).toBeVisible();
      },
      actions: page => [
        ['Feminine reference profile', page.getByRole('radio', { name: 'Feminine reference' })],
        ['Pitch band low handle', page.getByRole('slider', { name: 'Pitch band, low edge' })],
        ['Pitch band high field', page.getByRole('spinbutton', { name: 'Pitch band, high edge' })],
        button(page, 'Export backup'),
        button(page, 'Import backup'),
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
            // Three takes 19 days apart: enough for Home's trend and its "Hear 1 Sep against 20 Sep" link.
            await importBackup(page, server.url, reportBackup(['2026-09-01T00:00:00Z', '2026-09-10T00:00:00Z', '2026-09-20T00:00:00Z']));
            await route.open(page);
            await expect(page.locator('html')).toHaveAttribute('data-theme', colorScheme);
            await defineElementNames(page);
            const problems = [];
            for (const textSize of route.textSizes) {
              if (textSize !== 100) await page.addStyleTag({ content: `:root { font-size: ${textSize}% !important; }` });
              const at = `${textSize}% text:`;
              await scrollToTop(page, route.header);
              for (const problem of await shellControlProblems(page)) problems.push(`${at} ${problem}`);
              for (const [label, action] of [...shell(page, route.header), ...route.actions(page)]) {
                if (!(await action.isVisible())) problems.push(`${at} ${label} is not visible`);
                else for (const problem of await placementProblems(action)) problems.push(`${at} ${label} ${problem}`);
              }
              for (const problem of await pageProblems(page)) problems.push(`${at} ${problem}`);
              for (const problem of await route.problems?.(page, textSize) ?? []) problems.push(`${at} ${problem}`);
              for (const problem of await hiddenUnderTabBar(page)) problems.push(`${at} ${problem}`);
              for (const control of await unreachedControls(page)) problems.push(`${at} Tab never reaches ${control}`);
            }
            expect(problems, `${route.name} at ${width} px, ${colorScheme} theme`).toEqual([]);
          });
        });
      }
    }
  }
});
