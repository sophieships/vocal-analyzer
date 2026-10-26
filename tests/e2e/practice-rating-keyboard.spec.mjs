// The Practice recap's self-rating by keyboard alone (#949): from the first rating, the arrow
// keys move the choice through all five, each focused rating shows the focus ring, and picking
// never shows the numbers; Show results and Skip rating are reached with Tab and pressed with
// Enter. Before either, no number is on screen or in the accessibility tree. Once Show results
// locks the rating, the dots look locked (#997), in both themes and in forced colours, and the
// chosen rating stays readable. The take runs on the fixture runtime's stand-in Pyodide loader
// (release-fixture.mjs) and a fake microphone.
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
// "This session" scores, which the page holds before the rating, blurred and inert. Text under
// aria-hidden, such as a band-scale's edge numbers, is never read, so it is left out: the band's
// edges are known before the take and the target aside already says them.
async function takeValues(page) {
  const text = await page.locator('.recap-numbers, .session-cells').evaluateAll(nodes => nodes.map(node => {
    const copy = node.cloneNode(true);
    copy.querySelectorAll('[aria-hidden="true"]').forEach(hidden => hidden.remove());
    return copy.textContent;
  }).join(' '));
  return [...new Set(text.match(/\d+(?:\.\d+)?\s?(?:%|Hz)/g) ?? [])].map(value => value.toLowerCase());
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

// Each self-rating radio's name; the end radios carry the scale's end words.
const ratingName = n => ({ 1: '1 of 5, not yet', 5: '5 of 5, close' })[n] ?? `${n} of 5`;

// A dot's drawn look: its opacity, fill, glow, border and numeral colours, the fill as drawn over
// what the page paints behind the dot (as rounded "r,g,b"), and WCAG contrasts:
// its border against what the page paints behind the dot (the nearest ancestors' backgrounds,
// composited from the page's own down), and its numeral against the dot's fill over that, with
// the border and numeral first composited over what they are drawn on, so a translucent colour
// counts as the colour it draws.
// Given another dot's drawn fill, it also gives the contrast of its own drawn fill against that.
const dotLook = (dot, otherFill) => dot.evaluate((label, otherFill) => {
  const rgba = text => {
    const srgb = text.match(/^color\(srgb ([^)]+)\)$/)?.[1].split(/[\s/]+/).filter(Boolean).map(Number);
    if (srgb) return { r: srgb[0] * 255, g: srgb[1] * 255, b: srgb[2] * 255, a: srgb[3] ?? 1 };
    const parts = text.match(/^rgba?\(([^)]+)\)$/)?.[1].split(/[,\s/]+/).filter(Boolean).map(Number);
    if (!parts) throw new Error(`unparsed colour ${text}`);
    return { r: parts[0], g: parts[1], b: parts[2], a: parts[3] ?? 1 };
  };
  const over = (under, layer) => ({
    r: layer.r * layer.a + under.r * (1 - layer.a),
    g: layer.g * layer.a + under.g * (1 - layer.a),
    b: layer.b * layer.a + under.b * (1 - layer.a),
  });
  const layers = [];
  for (let node = label.parentElement; node; node = node.parentElement) {
    const layer = rgba(getComputedStyle(node).backgroundColor);
    if (layer.a > 0) layers.push(layer);
    if (layer.a === 1) break;
  }
  const behind = layers.reverse().reduce(over, { r: 255, g: 255, b: 255 });
  const luminance = ({ r, g, b }) => [r, g, b].map(value => value / 255)
    .map(value => (value <= 0.03928 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4))
    .reduce((sum, value, i) => sum + value * [0.2126, 0.7152, 0.0722][i], 0);
  const contrast = (a, b) => {
    const [lighter, darker] = [luminance(a), luminance(b)].sort((x, y) => y - x);
    return (lighter + 0.05) / (darker + 0.05);
  };
  const style = getComputedStyle(label);
  const drawnFill = over(behind, rgba(style.backgroundColor));
  return {
    opacity: Number(style.opacity),
    fill: style.backgroundColor,
    glow: style.boxShadow,
    border: style.borderTopColor,
    numeral: style.color,
    drawnFill: Object.values(drawnFill).map(Math.round).join(','),
    borderContrast: contrast(over(behind, rgba(style.borderTopColor)), behind),
    numeralContrast: contrast(over(drawnFill, rgba(style.color)), drawnFill),
    fillContrast: otherFill && contrast(drawnFill, rgba(`rgb(${otherFill})`)),
  };
}, otherFill);

// The dots ease their colours in over 0.2 s; wait until they have settled before reading them.
const settled = dots => expect.poll(() => dots.evaluateAll(all => all.flatMap(dot => dot.getAnimations()).length)).toBe(0);

// Press Show results and wait for its end state: the rating write has finished and the buttons
// are gone, so the rating is locked for good.
async function showResultsAndWait(page) {
  const button = page.getByRole('button', { name: 'Show results', exact: true });
  await button.click();
  await expect(button).toBeHidden();
}

for (const rating of [3, 5]) for (const theme of ['light', 'dark']) test(`Show results after rating ${rating} locks the self-rating visibly in the ${theme} theme, and the chosen rating stays readable`, async ({ page }) => {
  await page.addInitScript(choice => { localStorage.setItem('va-theme', choice); }, theme);
  const group = await stopATake(page);
  await expect(page.locator('html')).toHaveAttribute('data-theme', theme);
  await group.getByRole('radio', { name: ratingName(rating), exact: true }).check({ force: true });
  const dots = page.locator('.rate-dot');
  const chosen = dots.nth(rating - 1);
  const unchosen = rating < 5 ? dots.nth(4) : null;
  await settled(dots);
  const before = { chosen: await dotLook(chosen), unchosen: await unchosen?.evaluate(dot => Number(getComputedStyle(dot).opacity)) };
  await showResultsAndWait(page);
  await settled(dots);
  const after = { chosen: await dotLook(chosen), unchosen: await unchosen?.evaluate(dot => Number(getComputedStyle(dot).opacity)) };

  // A lit dot loses its fill once the rating is locked, whatever the rating, and keeps its
  // opacity, border and numeral, with the border at 3:1 and the numeral at 4.5:1: the readability
  // targets this page keeps for the locked chosen rating, which WCAG itself does not ask of an
  // inactive control.
  expect(after.chosen.fill).not.toEqual(before.chosen.fill);
  expect({ opacity: after.chosen.opacity, border: after.chosen.border, numeral: after.chosen.numeral })
    .toEqual({ opacity: before.chosen.opacity, border: before.chosen.border, numeral: before.chosen.numeral });
  expect(after.chosen.borderContrast).toBeGreaterThanOrEqual(3);
  expect(after.chosen.numeralContrast).toBeGreaterThanOrEqual(4.5);
  // An unchosen dot fades, and the chosen dot stays apart from it.
  if (unchosen) {
    expect(after.unchosen).toBeLessThan(before.unchosen);
    expect(after.chosen.opacity).toBeGreaterThan(after.unchosen);
  }
});

// Forced colours replace the amber with system colours, so the lock needs its own cue there.
// Playwright emulates forced colours in all three engines; WebKit skips this spec, as it skips
// the others here, where its file system access fails.
test('Show results after rating 5 locks the self-rating visibly in forced colours', async ({ page }) => {
  await page.emulateMedia({ forcedColors: 'active' });
  const group = await stopATake(page);
  expect(await page.evaluate(() => matchMedia('(forced-colors: active)').matches)).toBe(true);
  await group.getByRole('radio', { name: ratingName(5), exact: true }).check({ force: true });
  const dots = page.locator('.rate-dot');
  const look = () => dots.nth(4).evaluate(dot => {
    const style = getComputedStyle(dot);
    return { border: style.borderTopColor, numeral: style.color };
  });
  await settled(dots);
  const before = await look();
  await showResultsAndWait(page);
  await settled(dots);
  const after = await look();
  expect(after.border !== before.border || after.numeral !== before.numeral, `locked ${JSON.stringify(after)}, open ${JSON.stringify(before)}`).toBe(true);
});

// Forced colours drop the amber fill, border and glow that light the dots up to the chosen
// rating, so without a system-colour cue a lit dot draws like an unlit one (#1012). Chromium
// draws a dark forced palette for a dark colour scheme; Firefox's emulated palette is light in
// both.
for (const colorScheme of ['light', 'dark']) test(`in forced colours with a ${colorScheme} colour scheme, after rating 3 the lit dot 3 is filled at 3:1 against the unlit dot 5 and its numeral reads at 4.5:1, open and locked`, async ({ page }) => {
  await page.emulateMedia({ forcedColors: 'active', colorScheme });
  const group = await stopATake(page);
  expect(await page.evaluate(() => matchMedia('(forced-colors: active)').matches)).toBe(true);
  await group.getByRole('radio', { name: ratingName(3), exact: true }).check({ force: true });
  const dots = page.locator('.rate-dot');
  // Forced colours keep a fill's alpha, so the computed fill strings of a lit and an unlit dot
  // differ even when both draw as Canvas; compare the fills as drawn.
  const look = async () => {
    const { drawnFill } = await dotLook(dots.nth(4));
    const { fillContrast, numeralContrast } = await dotLook(dots.nth(2), drawnFill);
    return { fillContrast, numeralContrast };
  };
  await settled(dots);
  const open = await look();
  await showResultsAndWait(page);
  await settled(dots);
  const locked = await look();
  // Before and after the lock, the lit dot's fill stands apart from the unlit dot's at 3:1 and its
  // numeral reads at 4.5:1: the readability targets this page keeps for the chosen rating, open
  // and locked. They are WCAG's non-text and text minimums, which WCAG waives once the control is
  // inactive.
  expect(open.fillContrast, `open ${JSON.stringify(open)}`).toBeGreaterThanOrEqual(3);
  expect(open.numeralContrast, `open ${JSON.stringify(open)}`).toBeGreaterThanOrEqual(4.5);
  expect(locked.fillContrast, `locked ${JSON.stringify(locked)}`).toBeGreaterThanOrEqual(3);
  expect(locked.numeralContrast, `locked ${JSON.stringify(locked)}`).toBeGreaterThanOrEqual(4.5);
});

// The lit dots opt out of forcing, which would let the amber glow and the amber focus ring back
// in; they draw neither, and their focus ring keeps the colour forcing gives an unlit dot's.
test('in forced colours a lit dot focused by keyboard draws no glow and the same focus ring colour as an unlit one', async ({ page }) => {
  await page.emulateMedia({ forcedColors: 'active' });
  const group = await stopATake(page);
  expect(await page.evaluate(() => matchMedia('(forced-colors: active)').matches)).toBe(true);
  // With no rating chosen, Tab lands on the first rating without choosing it; Space chooses it.
  await group.getByRole('radio', { name: ratingName(1), exact: true }).focus();
  await page.keyboard.press('Shift+Tab');
  await page.keyboard.press('Tab');
  const dots = page.locator('.rate-dot');
  const ring = () => dots.nth(0).evaluate(dot => {
    const style = getComputedStyle(dot);
    return { glow: style.boxShadow, outline: style.outlineStyle, ringColour: style.outlineColor };
  });
  await settled(dots);
  const unlit = await ring();
  await page.keyboard.press('Space');
  await expect(group.getByRole('radio', { name: ratingName(1), exact: true })).toBeChecked();
  await settled(dots);
  const lit = await ring();
  expect(unlit.outline).toBe('solid');
  expect(lit).toEqual({ glow: 'none', outline: 'solid', ringColour: unlit.ringColour });
});

test('arrow keys move the self-rating through all five ratings with a visible focus ring, and the numbers stay hidden', async ({ page }) => {
  const group = await stopATake(page);
  const numbers = page.locator('.recap-numbers');
  // Tab into the group, as a keyboard user does: with no rating chosen, Tab lands on the first.
  await group.getByRole('radio', { name: ratingName(1), exact: true }).focus();
  await page.keyboard.press('Shift+Tab');
  await page.keyboard.press('Tab');
  await page.keyboard.press('Space');
  for (const n of [1, 2, 3, 4, 5]) {
    if (n > 1) await page.keyboard.press('ArrowRight');
    const radio = group.getByRole('radio', { name: ratingName(n), exact: true });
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

// The scale's end words are drawn beside the dots, outside the radios, so the end radios carry
// them in their names: a screen reader moving through the radios hears which end is which (#975).
test('the first and last self-ratings are named with the ends of the scale', async ({ page }) => {
  const group = await stopATake(page);
  const radios = group.getByRole('radio');
  await expect(radios).toHaveCount(5);
  await expect(radios.nth(0)).toHaveAccessibleName('1 of 5, not yet');
  await expect(radios.nth(2)).toHaveAccessibleName('3 of 5');
  await expect(radios.nth(4)).toHaveAccessibleName('5 of 5, close');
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
  await group.getByRole('radio', { name: ratingName(1), exact: true }).focus();
  // Show results is enabled by a pick; with no pick, Tab passes it and lands on Skip rating.
  if (action === 'Show results') await page.keyboard.press('Space');
  await page.keyboard.press('Tab');
  const button = page.getByRole('button', { name: action, exact: true });
  await expect(button).toBeFocused();
  await page.keyboard.press('Enter');

  await expect(numbers).not.toHaveClass(/\bblurred\b/);
  await expect(numbers).toBeFocused();
  expect(await lineShown(traceLine)).toBe(true);
  for (const n of [1, 2, 3, 4, 5]) await expect(group.getByRole('radio', { name: ratingName(n), exact: true })).toBeDisabled();
  await expect(group.getByRole('radio', { checked: true })).toHaveCount(action === 'Show results' ? 1 : 0);
  await expect(headline(page)).toHaveText(/^\d+:\d\d practiced · \d+% pitch in the target band$/);
  if (browserName === 'chromium') expect(readValues(values, await accessibleNames(page))).toEqual(values);
});
