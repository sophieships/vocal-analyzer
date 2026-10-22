// The Practice recap's self-rating by keyboard alone (#949): from the first rating, the arrow
// keys move the choice through all five, each focused rating shows the focus ring, and picking
// never shows the numbers; Show results and Skip rating are reached with Tab and pressed with
// Enter. Before either, no number is on screen or in the accessibility tree. The take runs on
// the fixture runtime's stand-in Pyodide loader (release-fixture.mjs) and a fake microphone.
import { expect, test } from '@playwright/test';
import { fakeMicrophone } from './browsers.mjs';
import { agreeToRuntimeDownload, assembleRelease, chooseGoalIfAsked, loggedTakeSeconds, site } from './releases.mjs';
import { skipWithoutFileSystem } from './seed.mjs';

test.use({ launchOptions: fakeMicrophone(), viewport: { width: 375, height: 667 } });

let server;
test.beforeAll(async () => { server = await site(await assembleRelease({ pyodide: true, voiced: true })); });
test.afterAll(async () => { await server?.close(); });

// Record a take of at least two seconds and stop it; returns the recap's rating group.
async function stopATake(page) {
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
  await expect(group).toBeVisible();
  return group;
}

// The names Chromium's accessibility tree exposes, read over CDP and lowercased (the tree applies
// `text-transform`): Playwright's role queries do not apply `inert`, so they cannot tell what a
// screen reader would reach.
async function accessibleNames(page) {
  const cdp = await page.context().newCDPSession(page);
  const { nodes } = await cdp.send('Accessibility.getFullAXTree');
  await cdp.detach();
  return nodes.filter(node => !node.ignored && node.name?.value).map(node => node.name.value.toLowerCase());
}

// The take's percentages and Hz values: the text of the recap's numbers and of the side panel's
// "This session" scores, which the page holds before the rating, blurred and inert.
async function takeValues(page) {
  const text = (await page.locator('.recap-numbers, .session-cells').allTextContents()).join(' ');
  return [...new Set(text.match(/\d+(?:\.\d+)?\s?(?:%|Hz)/g))].map(value => value.toLowerCase());
}
const readValues = (values, names) => values.filter(value => names.some(name => name.includes(value)));

// Whether a drawn line reaches the eye: not hidden by `visibility`, nor by `display` or an opacity
// of 0 on it or an ancestor. A flat line has no height, which Playwright's visibility check
// counts as hidden.
const lineShown = line => line.evaluate(path => {
  if (getComputedStyle(path).visibility !== 'visible') return false;
  for (let node = path; node; node = node.parentElement) {
    const style = getComputedStyle(node);
    if (style.display === 'none' || Number(style.opacity) === 0) return false;
  }
  return true;
});

const headline = page => page.getByText(/^\d+:\d\d practiced/);

test('arrow keys move the self-rating through all five ratings with a visible focus ring, and the numbers stay hidden', async ({ page }) => {
  const group = await stopATake(page);
  const numbers = page.locator('.recap-numbers');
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

for (const action of ['Show results', 'Skip rating']) test(`${action} is reached with Tab and pressed with Enter, and only then are the numbers shown and read`, async ({ page, browserName }) => {
  const group = await stopATake(page);
  const numbers = page.locator('.recap-numbers');
  await expect(headline(page)).toHaveText(/^\d+:\d\d practiced$/);
  const values = await takeValues(page);
  expect(values.length).toBeGreaterThan(0);
  if (browserName === 'chromium') expect(readValues(values, await accessibleNames(page))).toEqual([]);
  // The pitch trace's line keeps the colour of the take's last pitch state, so a blur alone
  // would still show whether the take ended in the band.
  const traceLine = page.locator('section[data-block="trace"] svg path');
  await expect(traceLine).toHaveAttribute('d', /^M /);
  expect(await lineShown(traceLine)).toBe(false);
  // Before a pick, Show results is disabled and looks it.
  const opacity = name => page.getByRole('button', { name, exact: true }).evaluate(button => Number(getComputedStyle(button).opacity));
  expect(await opacity('Show results')).toBeLessThan(await opacity('Skip rating'));
  await group.getByRole('radio', { name: '1 of 5', exact: true }).focus();
  // Show results is enabled by a pick; with no pick, Tab passes it and lands on Skip rating.
  if (action === 'Show results') await page.keyboard.press('Space');
  await page.keyboard.press('Tab');
  const button = page.getByRole('button', { name: action, exact: true });
  await expect(button).toBeFocused();
  await page.keyboard.press('Enter');

  await expect(numbers).not.toHaveClass(/\bblurred\b/);
  await expect(numbers).toBeFocused();
  expect(await lineShown(traceLine)).toBe(true);
  for (const n of [1, 2, 3, 4, 5]) await expect(group.getByRole('radio', { name: `${n} of 5`, exact: true })).toBeDisabled();
  await expect(group.getByRole('radio', { checked: true })).toHaveCount(action === 'Show results' ? 1 : 0);
  await expect(headline(page)).toHaveText(/^\d+:\d\d practiced · \d+% pitch in the target band$/);
  if (browserName === 'chromium') expect(readValues(values, await accessibleNames(page))).toEqual(values);
});
