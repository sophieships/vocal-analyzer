// The phone layout of every route, which depends on the compiled stylesheet that jsdom cannot
// apply. Runs against the assembled browser release (see README.md); layout.spec.mjs holds the
// other layout tests.
import { expect, test } from './fixtures.mjs';
import { fakeMicrophone, playTone } from './browsers.mjs';
import {
  agreeToRuntimeDownload,
  assembleRelease,
  chooseFeminineReference,
  site,
  takeLogged,
} from './releases.mjs';
import {
  defineElementNames,
  pageProblems,
  placementProblems,
  setTextSize,
  unreachedControls,
} from './phone-page.mjs';
import { hiddenUnderTabBar, scrollToTop, shell, shellControlProblems } from './phone-shell.mjs';
import {
  restoreBackup,
  openSettingsSection,
  reportBackup,
  skipWithoutFileSystem,
} from './seed.mjs';

// A Practice take in the tests below needs a fake microphone.
test.use({ baseURL: process.env.E2E_ORIGIN, launchOptions: fakeMicrophone() });

// Every route at phone widths: Progress, the Recordings library, a reading, Practice idle,
// running and at its recap, and Settings, at 375 and 390 px in both themes, at 100, 125 and 200%
// text size. In each state:
// - the page does not scroll sideways;
// - each primary action is inside the viewport and, scrolled to the middle of the viewport, is
//   the element under its own center rather than a sticky bar;
// - the sticky bars stack from the top of the viewport without gaps or overlap;
// - no control reaches into the side padding of the page's <main>;
// - no text is cut off by its own box or by an ancestor that hides overflow;
// - Tab reaches every visible control;
// - every control of the shell (header and tab bar) is at least 44 x 44 px and inside the
//   viewport, and scrolled to the end, the page's last content sits above the tab bar, or above
//   Practice's transport from Start until the recap resolves.
// A failure lists every problem of the test by text size and element.
test.describe('phone layout of every route', () => {
  // Opening a saved report runs on the stand-in Pyodide loader of this release's fixture runtime
  // (release-fixture.mjs).
  let server;
  test.beforeAll(async () => {
    server = await site(await assembleRelease({ pyodide: true }));
  });
  test.afterAll(async () => {
    await server?.close();
  });
  const HEIGHTS = { 375: 667, 390: 844 };

  const button = (page, name) => [
    `${name} button`,
    page.getByRole('button', { name, exact: true }),
  ];

  async function openPracticeTake(page) {
    await page.goto(`${server.url}#practice`);
    await chooseFeminineReference(page);
    const start = page.getByRole('button', { name: 'Start', exact: true });
    await expect(start).toBeEnabled();
    await start.click();
    const listening = page.getByRole('button', { name: 'Stop', exact: true });
    await agreeToRuntimeDownload(page, listening);
    await expect(listening).toBeVisible();
  }

  const routes = [
    {
      name: 'Progress',
      textSizes: [100, 125, 200],
      async open(page) {
        // A fresh profile tracks only, with no bands; the feminine reference profile gives the
        // trend its band lane.
        await page.goto(`${server.url}#practice`);
        await chooseFeminineReference(page);
        await page.goto(`${server.url}#progress`);
        await expect(page.locator('#progress-view .va-trend-chart')).toBeVisible();
      },
      actions: (page) => [
        ...['Pitch', 'Resonance', 'Expressiveness', '30 days', '90 days', 'All'].map((name) => [
          `${name} trend control`,
          page.locator('#progress-view .va-trend').getByRole('button', { name, exact: true }),
        ]),
        ['trend compare link', page.locator('#progress-view .va-trend__compare')],
      ],
    },
    {
      name: 'Recordings library',
      textSizes: [100, 125, 200],
      async open(page) {
        await page.goto(`${server.url}#recordings`);
        await expect(
          page.getByRole('region', { name: 'Recordings' }).getByRole('listitem')
        ).toHaveCount(3);
      },
      actions: (page) => [
        button(page, 'Add recording'),
        ['Search field', page.getByRole('searchbox', { name: 'Search recordings' })],
        ...['All', 'Recordings', 'Practice'].map((name) => [
          `${name} filter`,
          page.locator('#studio-library').getByRole('button', { name, exact: true }),
        ]),
        button(page, 'Select'),
        ['take-1 row', page.getByRole('button', { name: /^take-1 / })],
        button(page, 'Delete take-1'),
      ],
    },
    {
      name: 'Recording report',
      textSizes: [100, 125, 200],
      // The header shows Back to Recordings while a reading is the page.
      shell: 'back',
      async open(page) {
        await page.goto(`${server.url}#recordings/take-3`);
        const loaded = page.locator('#studio-top .va-reading__title').filter({ hasText: 'take-3' });
        await agreeToRuntimeDownload(page, loaded);
        await expect(loaded).toBeVisible();
      },
      actions: (page) => [
        button(page, 'Play'),
        ['seek bar', page.getByRole('slider', { name: 'Seek within recording' })],
        ['speed button', page.locator('#speed-btn')],
        [
          'All measurements button',
          page
            .locator('.va-reading__actions[data-place="end"]')
            .getByRole('button', { name: 'All measurements' }),
        ],
        ['Edit bands link', page.getByRole('link', { name: 'Edit bands' })],
      ],
    },
    {
      name: 'All measurements',
      textSizes: [100, 125, 200],
      // The header's Back names the recording while the page is open.
      shell: 'back',
      backTo: 'take-3',
      async open(page) {
        await page.goto(`${server.url}#recordings/take-3`);
        const loaded = page.locator('#studio-top .va-reading__title').filter({ hasText: 'take-3' });
        await agreeToRuntimeDownload(page, loaded);
        await expect(loaded).toBeVisible();
        await page
          .locator('.va-reading__actions[data-place="end"]')
          .getByRole('button', { name: 'All measurements' })
          .click();
        await expect(page.locator('#studio-measurements .va-measure').first()).toBeVisible();
        await expect(page.locator('#studio-measurements .va-chart').first()).toBeVisible();
      },
      actions: (page) => [
        ['first Explain control', page.locator('#studio-measurements .va-explain').first()],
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
      actions: (page) => [
        button(page, 'Start'),
        ['Exercise picker', page.getByRole('combobox', { name: 'Exercise' })],
        button(page, 'Explain pitch'),
        button(page, 'Take settings'),
      ],
    },
    {
      name: 'Practice waiting for voice',
      shell: 'running',
      textSizes: [100, 125, 200],
      microphoneHz: 0,
      async open(page) {
        await openPracticeTake(page);
        await expect(page.getByText('Ready when you are', { exact: true })).toBeVisible();
      },
      actions: (page) => [button(page, 'Stop'), button(page, 'Explain pitch')],
    },
    {
      name: 'Practice running',
      shell: 'running',
      textSizes: [100, 125, 200],
      async open(page) {
        await openPracticeTake(page);
        await expect(page.locator('.va-gauge[data-metric="pitch"] .lg-value')).toBeVisible();
      },
      actions: (page) => [button(page, 'Stop')],
    },
    {
      name: 'Practice recap',
      shell: 'recap',
      textSizes: [100, 125, 200],
      async open(page) {
        await openPracticeTake(page);
        // A take shorter than one second of audio is not kept.
        await takeLogged(page);
        await page.getByRole('button', { name: 'Stop', exact: true }).click();
        await expect(page.getByRole('region', { name: 'Take recap' })).toBeVisible();
      },
      // Each rating is a visually hidden radio; its label is the cell a finger presses.
      actions: (page) => [
        button(page, 'Play the take'),
        ...[1, 2, 3, 4, 5].map((n) => [
          `${n} of 5 rating`,
          page.locator('label', {
            has: page.getByRole('radio', {
              name: ['1 of 5, Far from it', '2 of 5', '3 of 5', '4 of 5', '5 of 5, Very close'][
                n - 1
              ],
              exact: true,
            }),
          }),
        ]),
        button(page, 'Skip to the numbers'),
        button(page, 'Discard'),
        button(page, 'Save and analyze'),
      ],
      // Save grows with its label, and at 200% text, where Discard and Save cannot share a row,
      // the row wraps.
      async problems(page, textSize) {
        const save = page.getByRole('button', { name: 'Save and analyze', exact: true });
        const problems = [];
        if (
          await save.evaluate(
            (node) => node.scrollWidth > node.clientWidth || node.scrollHeight > node.clientHeight
          )
        ) {
          problems.push('the Save and analyze label overflows its button');
        }
        const discard = await page
          .getByRole('button', { name: 'Discard', exact: true })
          .boundingBox();
        if (textSize === 200 && (await save.boundingBox()).y < discard.y + discard.height) {
          problems.push(
            'the recap actions do not wrap: Save and analyze shares a row with Discard'
          );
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
      actions: (page) => [
        ['Feminine reference profile', page.getByRole('radio', { name: 'Feminine reference' })],
        ['Pitch band low handle', page.getByRole('slider', { name: 'Pitch band, low edge' })],
        ['Pitch band high field', page.getByRole('spinbutton', { name: 'Pitch band, high edge' })],
        button(page, 'Export backup'),
        button(page, 'Restore backup'),
      ],
    },
  ];

  for (const route of routes) {
    for (const width of [375, 390]) {
      for (const colorScheme of ['light', 'dark']) {
        test.describe(() => {
          test.use({ colorScheme, viewport: { width, height: HEIGHTS[width] } });

          test(`${route.name} at ${width} px in the ${colorScheme} theme`, async ({
            context,
            page,
          }) => {
            // Hold the microphone at silence or a steady pitch throughout the layout and Tab checks.
            await playTone(context, [[route.microphoneHz ?? 200, 1]]);
            await skipWithoutFileSystem(page, server.url);
            // Playwright's Firefox does not carry the emulated color scheme into this release's
            // cross-origin isolated pages, so the theme is also chosen as the theme toggle does.
            await page.evaluate((theme) => {
              localStorage.setItem('va-theme', theme);
            }, colorScheme);
            await page.reload();
            // Three takes 19 days apart: enough for the Progress trend and its "Hear Sep 1 against Sep 20" link.
            await restoreBackup(
              page,
              server.url,
              reportBackup(['2026-09-01T00:00:00Z', '2026-09-10T00:00:00Z', '2026-09-20T00:00:00Z'])
            );
            await route.open(page);
            await expect(page.locator('html')).toHaveAttribute('data-theme', colorScheme);
            await defineElementNames(page);
            const problems = [];
            for (const textSize of route.textSizes) {
              if (textSize !== 100) await setTextSize(page, textSize);
              const at = `${textSize}% text:`;
              await scrollToTop(page, route.shell);
              for (const problem of await shellControlProblems(page))
                problems.push(`${at} ${problem}`);
              for (const [label, action] of [
                ...shell(page, route.shell, route.backTo),
                ...route.actions(page),
              ]) {
                if (!(await action.isVisible())) problems.push(`${at} ${label} is not visible`);
                else
                  for (const problem of await placementProblems(action))
                    problems.push(`${at} ${label} ${problem}`);
              }
              for (const problem of await pageProblems(page)) problems.push(`${at} ${problem}`);
              for (const problem of (await route.problems?.(page, textSize)) ?? [])
                problems.push(`${at} ${problem}`);
              for (const problem of await hiddenUnderTabBar(page))
                problems.push(`${at} ${problem}`);
              for (const control of await unreachedControls(page))
                problems.push(`${at} Tab never reaches ${control}`);
            }
            expect(problems, `${route.name} at ${width} px, ${colorScheme} theme`).toEqual([]);
          });
        });
      }
    }
  }
});
