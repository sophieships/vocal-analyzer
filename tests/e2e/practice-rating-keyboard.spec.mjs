// The Practice recap's Rating by keyboard alone (#949, #1084): the arrow keys move the choice
// through all five ratings with a visible focus ring and show no number; Enter, or Tab out of the
// group, rates the take, and Skip to the numbers is reached with Tab and pressed with Enter.
// Before either, no number from the take is in the page or the accessibility tree. The chosen
// rating stays apart from the others in both themes and in forced colors. The take hears a
// microphone that plays a steady 200 Hz tone (playTone in browsers.mjs).
import { expect, test } from './fixtures.mjs';
import { fakeMicrophone, playTone } from './browsers.mjs';
import {
  assembleRelease,
  chooseFeminineReference,
  site,
  agreeToRuntimeDownload,
  takeLogged,
} from './releases.mjs';
import { skipWithoutFileSystem } from './seed.mjs';

test.use({ launchOptions: fakeMicrophone(), viewport: { width: 375, height: 667 } });

let server;
test.beforeAll(async () => {
  server = await site(await assembleRelease({ pyodide: true }));
});
test.afterAll(async () => {
  await server?.close();
});
test.beforeEach(async ({ context }) => {
  await playTone(context, [[200, 1]]);
});

// Record a take of at least two seconds and stop it; returns the recap's rating group.
async function stopATake(page) {
  await skipWithoutFileSystem(page, server.url);
  await page.goto(`${server.url}#practice`);
  await chooseFeminineReference(page);
  const start = page.getByRole('button', { name: 'Start', exact: true });
  await expect(start).toBeEnabled();
  await start.click();
  const listening = page.getByRole('button', { name: 'Stop', exact: true });
  await agreeToRuntimeDownload(page, listening);
  // The capture starts and delivers its audio as fast as the runner's load allows, so both waits run
  // on the test's timeout.
  await expect(listening).toBeVisible({ timeout: 0 });
  // A take shorter than one second of audio is not kept.
  await takeLogged(page);
  await page.getByRole('button', { name: 'Stop', exact: true }).click();
  const group = page.getByRole('radiogroup', {
    name: "How close did that sound to the voice you're building?",
  });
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
  return nodes
    .filter((node) => !node.ignored && node.name?.value)
    .map((node) => node.name.value.toLowerCase());
}

// The take's percentages and Hz values: the text of the recap, which holds none of them from Stop
// until the rating or Skip (#953). Text under aria-hidden, such as a band-scale's edge numbers, is
// never read, so it is left out: the band's edges are known before the take and the target line
// already says them.
async function takeValues(page) {
  const text = await page.getByRole('region', { name: 'Take recap' }).evaluateAll((nodes) =>
    nodes
      .map((node) => {
        const copy = node.cloneNode(true);
        copy.querySelectorAll('[aria-hidden="true"]').forEach((hidden) => hidden.remove());
        return copy.textContent;
      })
      .join(' ')
  );
  return [...new Set(text.match(/\d+(?:\.\d+)?\s?(?:%|Hz)/g) ?? [])].map((value) =>
    value.toLowerCase()
  );
}
const readValues = (values, names) =>
  values.filter((value) => names.some((name) => name.includes(value)));

// The recap's numbers, which are in the page only once the take is rated or the rating skipped.
const numbers = (page) => page.locator('.va-recap__numbers');

// Each rating radio's name; the end radios carry the scale's end words.
const ratingName = (n) => ({ 1: '1 of 5, Far from it', 5: '5 of 5, Very close' })[n] ?? `${n} of 5`;

// Tab into the group, as a keyboard user does: with no rating chosen, Tab lands on the first.
async function tabIntoRating(page, group) {
  await group.getByRole('radio', { name: ratingName(1), exact: true }).focus();
  await page.keyboard.press('Shift+Tab');
  await page.keyboard.press('Tab');
}

// What an option draws: its border and inset ring, and the WCAG contrast of the border it shows
// (the inset ring when there is one) against the option's own fill.
const optionLook = (option) =>
  option.evaluate((label) => {
    const style = getComputedStyle(label);
    return {
      fill: style.backgroundColor,
      ring: style.boxShadow,
      border: `${style.borderTopWidth} ${style.borderTopColor}`,
    };
  });

for (const theme of ['light', 'dark'])
  test(`the chosen rating stands apart from the others in the ${theme} theme while the arrow keys browse`, async ({
    page,
  }) => {
    await page.addInitScript((choice) => {
      localStorage.setItem('va-theme', choice);
    }, theme);
    const group = await stopATake(page);
    await expect(page.locator('html')).toHaveAttribute('data-theme', theme);
    await tabIntoRating(page, group);
    await page.keyboard.press('ArrowRight');
    await page.keyboard.press('ArrowRight');
    await expect(group.getByRole('radio', { name: ratingName(3), exact: true })).toBeChecked();
    const options = page.locator('.va-rating__option');
    const chosen = await optionLook(options.nth(2));
    const other = await optionLook(options.nth(4));
    expect(chosen.ring).not.toBe('none');
    expect(other.ring).toBe('none');
    expect(chosen.fill).not.toBe(other.fill);
    await expect(numbers(page)).toHaveCount(0);
  });

// Forced colors drop the fill and the inset ring, so the choice needs a system-color cue there
// (#1012): a Highlight border, which leaves the outline to the focus ring.
test('in forced colors the chosen rating has its own border and keeps the focus ring', async ({
  page,
}) => {
  await page.emulateMedia({ forcedColors: 'active' });
  const group = await stopATake(page);
  expect(await page.evaluate(() => matchMedia('(forced-colors: active)').matches)).toBe(true);
  await tabIntoRating(page, group);
  await page.keyboard.press('ArrowRight');
  const options = page.locator('.va-rating__option');
  const chosen = await options.nth(1).evaluate((label) => {
    const style = getComputedStyle(label);
    return { border: style.borderTopWidth, outline: style.outlineStyle };
  });
  const other = await optionLook(options.nth(4));
  expect(chosen).toEqual({ border: '3px', outline: 'solid' });
  expect(other.border.startsWith('1px')).toBe(true);
});

test('arrow keys move the rating through all five with a visible focus ring, show no number, and Tab out rates the take', async ({
  page,
}) => {
  const group = await stopATake(page);
  await tabIntoRating(page, group);
  for (const n of [1, 2, 3, 4, 5]) {
    if (n > 1) await page.keyboard.press('ArrowRight');
    const radio = group.getByRole('radio', { name: ratingName(n), exact: true });
    await expect(radio).toBeFocused();
    if (n > 1) await expect(radio).toBeChecked();
    await expect(numbers(page)).toHaveCount(0);
    // The option drawn for the focused radio: `.va-rating__option:has(:focus-visible)` outlines it.
    const ring = await page
      .locator('.va-rating__option')
      .nth(n - 1)
      .evaluate((option) => {
        const style = getComputedStyle(option);
        return { style: style.outlineStyle, width: style.outlineWidth };
      });
    expect(ring, `focus ring on rating ${n}`).toEqual({ style: 'solid', width: '2px' });
  }
  await page.keyboard.press('Tab');
  await expect(numbers(page)).toBeVisible();
  // The Rating stays with the choice, which takes the focus back from Skip, gone with the reveal.
  await expect(group.getByRole('radio', { name: ratingName(5), exact: true })).toBeChecked();
  await expect(group.getByRole('radio', { name: ratingName(5), exact: true })).toBeFocused();
});

// The scale's end words are drawn under the options, outside the radios, so the end radios carry
// them in their names: a screen reader moving through the radios hears which end is which (#975).
test('the first and last ratings are named with the ends of the scale', async ({ page }) => {
  const group = await stopATake(page);
  const radios = group.getByRole('radio');
  await expect(radios).toHaveCount(5);
  await expect(radios.nth(0)).toHaveAccessibleName('1 of 5, Far from it');
  await expect(radios.nth(2)).toHaveAccessibleName('3 of 5');
  await expect(radios.nth(4)).toHaveAccessibleName('5 of 5, Very close');
});

for (const action of ['Enter on a rating', 'Skip to the numbers'])
  test(`${action} shows the numbers, and only then are they in the page and read`, async ({
    page,
    browserName,
  }) => {
    const group = await stopATake(page);
    await expect(page.getByText(/ take, \d+:\d\d$/).filter({ visible: true })).toBeVisible();
    expect(await takeValues(page)).toEqual([]);
    await tabIntoRating(page, group);
    if (action === 'Enter on a rating') {
      await page.keyboard.press('ArrowRight');
      await page.keyboard.press('Enter');
    } else {
      // Tab leaves the group without a choice and lands on Skip to the numbers.
      await page.keyboard.press('Tab');
      const skip = page.getByRole('button', { name: 'Skip to the numbers', exact: true });
      await expect(skip).toBeFocused();
      await page.keyboard.press('Enter');
    }
    // A rating keeps the focus on the choice; Skip, gone with the reveal, hands it to the numbers.
    await expect(
      action === 'Skip to the numbers'
        ? numbers(page)
        : group.getByRole('radio', { name: ratingName(2), exact: true })
    ).toBeFocused();
    await expect(group).toBeVisible();
    await expect(page.getByText('Time in your band', { exact: true })).toBeVisible();
    const values = await takeValues(page);
    expect(values.length).toBeGreaterThan(0);
    if (browserName === 'chromium')
      expect(readValues(values, await accessibleNames(page))).toEqual(values);
  });
