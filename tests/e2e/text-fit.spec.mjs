// Text fits its box on every route at a phone and two desktop widths (#1182), which depends on the
// compiled stylesheet that jsdom cannot apply. In each state:
// - no word breaks across lines when it fits on one line of its column;
// - no segmented option wraps its label when the label fits on one line of its column;
// - the page does not scroll sideways;
// - no button or segment cuts off its label.
// The library holds three recordings; the third has a transcript whose word "Author" is a
// 90-letter Georgian token, which the transcript rows show.
import { expect, test } from './fixtures.mjs';
import {
  agreeToRuntimeDownload,
  assembleRelease,
  chooseFeminineReference,
  site,
} from './releases.mjs';
import {
  SPEECH_REPORT,
  backupFile,
  restoreBackup,
  openSettingsSection,
  skipWithoutFileSystem,
} from './seed.mjs';

const LONG_TOKEN = 'საქართველო'.repeat(9);

// SPEECH_REPORT with LONG_TOKEN in place of "Author" in its transcript and aligned words.
function longTokenReport() {
  const report = structuredClone(SPEECH_REPORT);
  const swap = (segment) =>
    segment.text === 'Author' ? { ...segment, text: LONG_TOKEN } : segment;
  report.transcript.full_text = report.transcript.full_text.replace('Author', LONG_TOKEN);
  report.transcript.segments = report.transcript.segments.map(swap);
  report.timeline.word_segments = report.timeline.word_segments.map(swap);
  return report;
}

function libraryBackup() {
  const timestamps = ['2026-09-01T00:00:00Z', '2026-09-10T00:00:00Z', '2026-09-20T00:00:00Z'];
  return backupFile(
    timestamps.map((timestamp, index) => ({
      id: `take-${index + 1}`,
      filename: `take-${index + 1}.wav`,
      label: null,
      timestamp,
      has_audio: true,
      result: index === 2 ? longTokenReport() : SPEECH_REPORT,
    })),
    { audio: true }
  );
}

// Problems with how the page's text is laid out, each naming its element.
const textFitProblems = (page) =>
  page.evaluate(() => {
    const name = (node) =>
      `${node.tagName.toLowerCase()}${node.id ? `#${node.id}` : ''}` +
      ` "${(node.getAttribute('aria-label') ?? node.textContent).trim().replace(/\s+/g, ' ').slice(0, 40)}"`;
    const visible = (node) =>
      node.checkVisibility({ visibilityProperty: true, contentVisibilityAuto: true });
    const problems = [];
    const root = document.documentElement;
    if (root.scrollWidth > root.clientWidth) {
      const outside = (node) => node.getBoundingClientRect().right > root.clientWidth + 1;
      const culprits = [...document.body.querySelectorAll('*')]
        .filter((node) => outside(node) && !outside(node.parentElement))
        .map(name);
      problems.push(
        `the page scrolls sideways by ${root.scrollWidth - root.clientWidth} px; past its right edge: ${culprits.join(', ')}`
      );
    }

    // A control's label is its text; an inset ::after that widens the hit area is not.
    const label = document.createRange();
    for (const control of document.body.querySelectorAll('button')) {
      if (!visible(control) || !control.textContent.trim()) continue;
      label.selectNodeContents(control);
      const text = label.getBoundingClientRect();
      const box = control.getBoundingClientRect();
      if (text.width && (text.left < box.left - 1 || text.right > box.right + 1)) {
        problems.push(
          `${name(control)} cuts off its label: ${Math.round(text.width)} px of text in ${Math.round(box.width)} px`
        );
      }
    }

    // A word is the text between spaces, hyphens, dashes and slashes, where a line may break. Its
    // line boxes are its client rects; rects on more than one line mean it broke. A word wider than
    // the column it sits in has to break, so only a word that fits is a problem. The column is the
    // nearest block around the text that is neither inline, a button nor a flex item: those take
    // the width their siblings leave them, which says nothing about the room the text has.
    const flexItem = (node) => getComputedStyle(node.parentElement).display.endsWith('flex');
    const blockOf = (node) => {
      let block = node.parentElement;
      while (
        block.parentElement &&
        (block.closest('button') ||
          getComputedStyle(block).display.startsWith('inline') ||
          flexItem(block))
      )
        block = block.parentElement;
      return block;
    };
    const contentWidth = (block) => {
      const style = getComputedStyle(block);
      return block.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight);
    };
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    const range = document.createRange();
    for (let text = walker.nextNode(); text; text = walker.nextNode()) {
      const parent = text.parentElement;
      if (!parent || parent.closest('svg, script, style, [aria-hidden="true"]') || !visible(parent))
        continue;
      for (const match of text.data.matchAll(/[^\s\-‐–—/]+/g)) {
        range.setStart(text, match.index);
        range.setEnd(text, match.index + match[0].length);
        const rects = [...range.getClientRects()].filter((rect) => rect.width > 0);
        const lines = new Set(rects.map((rect) => Math.round(rect.top)));
        if (lines.size < 2) continue;
        const width = rects.reduce((sum, rect) => sum + rect.width, 0);
        const block = blockOf(text);
        if (width <= contentWidth(block) + 1) {
          problems.push(
            `${name(parent)} breaks "${match[0]}" over ${lines.size} lines in ${Math.round(contentWidth(block))} px`
          );
        }
      }
    }

    // A segment's label wraps only when the whole label does not fit on one line of the column.
    for (const option of document.body.querySelectorAll('.va-seg__btn')) {
      if (!visible(option) || !option.firstChild) continue;
      range.selectNodeContents(option);
      const rects = [...range.getClientRects()].filter((rect) => rect.width > 0);
      const lines = new Set(rects.map((rect) => Math.round(rect.top)));
      const column = contentWidth(blockOf(option.firstChild));
      if (lines.size > 1 && rects.reduce((sum, rect) => sum + rect.width, 0) <= column) {
        problems.push(
          `${name(option)} wraps its label over ${lines.size} lines in a ${Math.round(column)} px column`
        );
      }
    }
    return problems;
  });

test.describe('text fits on every route', () => {
  // Opening a saved report runs on the stand-in Pyodide loader of this release's fixture runtime
  // (release-fixture.mjs).
  let server;
  test.beforeAll(async () => {
    server = await site(await assembleRelease({ pyodide: true }));
  });
  test.afterAll(async () => {
    await server?.close();
  });

  const routes = [
    {
      name: 'Progress',
      async open(page) {
        await page.goto(`${server.url}#progress`);
        await expect(page.locator('#progress-view .va-trend-chart')).toBeVisible();
      },
    },
    {
      name: 'Recordings library',
      async open(page) {
        await page.goto(`${server.url}#recordings`);
        await expect(
          page.getByRole('region', { name: 'Recordings' }).getByRole('listitem')
        ).toHaveCount(3);
      },
    },
    {
      name: 'Studio report',
      async open(page) {
        await page.goto(`${server.url}#recordings/take-3`);
        const loaded = page.locator('#studio-top .va-reading__title').filter({ hasText: 'take-3' });
        await agreeToRuntimeDownload(page, loaded);
        await expect(loaded).toBeVisible();
        await expect(page.locator('.va-trow__word').filter({ hasText: LONG_TOKEN })).toBeVisible();
      },
    },
    {
      name: 'All measurements',
      async open(page) {
        await page.goto(`${server.url}#recordings/take-3`);
        const loaded = page.locator('#studio-top .va-reading__title').filter({ hasText: 'take-3' });
        await agreeToRuntimeDownload(page, loaded);
        await expect(loaded).toBeVisible();
        await page
          .getByRole('button', { name: 'All measurements' })
          .filter({ visible: true })
          .click();
        await expect(page.locator('#studio-measurements .va-measure').first()).toBeVisible();
      },
    },
    {
      name: 'Practice',
      async open(page) {
        await page.goto(`${server.url}#practice`);
        await expect(page.getByRole('button', { name: 'Start', exact: true })).toBeEnabled();
      },
    },
    {
      name: 'Settings',
      async open(page) {
        await page.goto(`${server.url}#settings`);
        await openSettingsSection(page, 'Display');
        await expect(page.getByRole('group', { name: 'Appearance' })).toBeVisible();
      },
    },
  ];

  for (const route of routes) {
    for (const width of [390, 1280, 1920]) {
      test.describe(() => {
        test.use({ colorScheme: 'dark', viewport: { width, height: 900 } });

        test(`${route.name} at ${width} px`, async ({ page }) => {
          await skipWithoutFileSystem(page, server.url);
          // Playwright's Firefox does not carry the emulated color scheme into this release's
          // cross-origin isolated pages, so the theme is chosen as the theme toggle stores it.
          await page.evaluate(() => {
            localStorage.setItem('va-theme', 'dark');
          });
          await page.reload();
          await restoreBackup(page, server.url, libraryBackup());
          // The profile gives the report its pitch band, which the transcript rows read against.
          await chooseFeminineReference(page);
          await route.open(page);
          expect(await textFitProblems(page), `${route.name} at ${width} px`).toEqual([]);
        });
      });
    }
  }
});
