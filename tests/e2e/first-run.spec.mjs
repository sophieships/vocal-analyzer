// First run (SETTINGS.md "First run") in the assembled browser release on a 390 x 844 phone: the
// whole path from a new profile to Practice, Skip setup to Practice, and the Recordings start to its file
// picker. Each covers the page, so the header and tab bar are hidden while it shows, its buttons
// are 44 px tall, and the page does not scroll sideways. jsdom covers each step's copy, the saves
// and the gender-coding states (tests/test_web/test_first_run_dom.py).
import { expect, test } from './fixtures.mjs';
import { skipWithoutFileSystem } from './seed.mjs';

test.use({ viewport: { width: 390, height: 844 }, firstRun: true });

const ORIGIN = process.env.E2E_ORIGIN;

async function openFirstRun(page) {
  // The browser build keeps its settings in the origin private file system.
  await skipWithoutFileSystem(page, ORIGIN);
  const heading = page.getByRole('heading', { level: 1, name: 'Choose a starting point' });
  await expect(heading).toBeFocused();
  await expect(page.locator('body > nav.va-tabbar')).toBeHidden();
  return heading;
}

async function expectFits(page) {
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth
  );
  expect(overflow).toBe(0);
  // The Switch draws a 28 px track and takes presses over 44 px around it (controls.css).
  for (const control of await page.locator('.va-first-run button:not([role="switch"])').all()) {
    // Firefox reports a 44 px box as 43.99998 px, so the check allows 0.001 px.
    expect((await control.boundingBox()).height).toBeGreaterThanOrEqual(43.999);
  }
}

async function continueTo(page, heading) {
  await page.getByRole('button', { name: 'Continue', exact: true }).click();
  await expect(page.getByRole('heading', { level: 1, name: heading })).toBeFocused();
  await expectFits(page);
}

test('a new profile chooses its starting point in four steps and opens Practice ready', async ({
  page,
}) => {
  await openFirstRun(page);
  await expectFits(page);
  await expect(
    page.getByRole('button', { name: 'Choose a starting point to continue' })
  ).toBeDisabled();
  await page.getByRole('radio', { name: 'Feminine reference' }).click();

  await continueTo(page, 'How your band reads');
  await expect(page.locator('.va-first-run__examples .va-band-scale')).toHaveCount(2);

  await continueTo(page, 'Your voice stays in this browser');
  await expect(
    page.getByText(
      'Vocal Analyzer runs in this browser. It measures and saves your voice on this device and uploads nothing.'
    )
  ).toBeVisible();

  await continueTo(page, 'Where would you like to start?');
  await expect(page.getByRole('button', { name: 'Skip setup' })).toHaveCount(0);
  await page.getByRole('button', { name: 'Practice live' }).click();

  await expect(page).toHaveURL(/#practice$/);
  await expect(page.locator('.va-first-run')).toHaveCount(0);
  await expect(page.locator('body > nav.va-tabbar')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Start', exact: true }).first()).toBeEnabled();
  await expect(page.getByRole('button', { name: 'Stop', exact: true })).toHaveCount(0);

  // The choice saved: a reload opens Practice, and Settings shows the profile chosen.
  await page.reload();
  await expect(page.locator('.va-first-run')).toHaveCount(0);
  await page.evaluate(() => {
    location.hash = '#settings';
  });
  await expect(page.getByRole('radio', { name: 'Feminine reference' })).toHaveAttribute(
    'aria-checked',
    'true'
  );
});

test('Skip setup starts on tracking only and opens Practice', async ({ page }) => {
  await openFirstRun(page);
  await page.getByRole('radio', { name: 'Masculine reference' }).click();
  await continueTo(page, 'How your band reads');
  await page.getByRole('button', { name: 'Skip setup' }).click();

  await expect(page.locator('.va-first-run')).toHaveCount(0);
  await expect(
    page.locator('#practice-view').getByRole('button', { name: 'Start', exact: true })
  ).toBeVisible();
  await expect(page.locator('body > nav.va-tabbar')).toBeVisible();

  await page.reload();
  await expect(
    page.locator('#practice-view').getByRole('button', { name: 'Start', exact: true })
  ).toBeVisible();
  await expect(page.locator('.va-first-run')).toHaveCount(0);
  await page.evaluate(() => {
    location.hash = '#settings';
  });
  await expect(page.getByRole('radio', { name: 'Tracking only' })).toHaveAttribute(
    'aria-checked',
    'true'
  );
});

test('Analyze a recording opens Recordings with its file picker', async ({ page }) => {
  await openFirstRun(page);
  await page.getByRole('radio', { name: 'Androgynous reference' }).click();
  await continueTo(page, 'How your band reads');
  await continueTo(page, 'Your voice stays in this browser');
  await continueTo(page, 'Where would you like to start?');
  const chooser = page.waitForEvent('filechooser');
  await page.getByRole('button', { name: 'Analyze a recording' }).click();
  await chooser;
  await expect(page).toHaveURL(/#recordings$/);
  await expect(page.locator('.va-first-run')).toHaveCount(0);
});
