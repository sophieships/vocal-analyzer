// The Practice recap's self-rating by keyboard alone (#949): from the first rating, the arrow
// keys move the choice through all five, each focused rating shows the focus ring, and picking
// never shows the numbers. The take runs on the fixture runtime's stand-in Pyodide loader
// (release-fixture.mjs) and a fake microphone.
import { expect, test } from '@playwright/test';
import { fakeMicrophone } from './browsers.mjs';
import { agreeToRuntimeDownload, assembleRelease, chooseGoalIfAsked, loggedTakeSeconds, site } from './releases.mjs';
import { skipWithoutFileSystem } from './seed.mjs';

test.use({ launchOptions: fakeMicrophone(), viewport: { width: 375, height: 667 } });

let server;
test.beforeAll(async () => { server = await site(await assembleRelease({ pyodide: true })); });
test.afterAll(async () => { await server?.close(); });

test('arrow keys move the self-rating through all five ratings with a visible focus ring, and the numbers stay hidden', async ({ page }) => {
  await skipWithoutFileSystem(page, server.url);
  await page.goto(`${server.url}#practice`);
  await chooseGoalIfAsked(page);
  const start = page.getByRole('button', { name: 'Start', exact: true });
  await expect(start).toBeEnabled();
  await start.click();
  const listening = page.getByText('Listening…');
  await agreeToRuntimeDownload(page, 'start', listening);
  await expect(listening).toBeVisible();
  // A take shorter than one second of audio is not kept.
  await expect.poll(() => loggedTakeSeconds(page)).toBeGreaterThanOrEqual(2);
  await page.getByRole('button', { name: 'Stop', exact: true }).click();

  const group = page.getByRole('group', { name: "How close did that sound to the voice you're building?" });
  const numbers = page.locator('.recap-numbers');
  await expect(group).toBeVisible();
  // Tab into the group, as a keyboard user does: with no rating chosen, Tab lands on the first.
  await group.getByRole('radio', { name: '1 of 5', exact: true }).focus();
  await page.keyboard.press('Shift+Tab');
  await page.keyboard.press('Tab');
  await page.keyboard.press('Space');
  for (const n of [1, 2, 3, 4, 5]) {
    if (n > 1) await page.keyboard.press('ArrowRight');
    const radio = group.getByRole('radio', { name: `${n} of 5`, exact: true });
    await expect(radio).toBeFocused();
    await expect(radio).toBeChecked();
    await expect(group.getByRole('radio', { checked: true })).toHaveCount(1);
    await expect(numbers).toHaveClass(/\bblurred\b/);
    // The dot drawn for the focused radio: `.rate-dot:has(:focus-visible)` outlines it.
    const ring = await page.locator('.rate-dot').nth(n - 1).evaluate(dot => {
      const style = getComputedStyle(dot);
      return { style: style.outlineStyle, width: style.outlineWidth };
    });
    expect(ring, `focus ring on rating ${n}`).toEqual({ style: 'solid', width: '2px' });
  }
});
