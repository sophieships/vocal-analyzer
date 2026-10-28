// The phone fold checks for layout.spec.mjs (#1085): how Home and a Studio reading are opened for
// them, and what of the first screen ends under the bar it must clear.
import { agreeToRuntimeDownload, chooseFeminineReference, expect } from './releases.mjs';
import { importBackup, reportBackup, skipWithoutFileSystem } from './seed.mjs';

const HERO_SCALES = '.va-reading .va-band-scale[data-size="hero"]';

// Three recordings on the demo profile (#900 item 9: the Feminine reference, 165-255 Hz,
// 1175-1300 Hz and 3.0-6.0 ST), and take-3's reading open in `viewport` at the site at `url`.
// Opening the reading installs the runtime, which Home's Next row needs.
export async function openFoldReading(page, url, viewport) {
  await skipWithoutFileSystem(page, url);
  await page.setViewportSize(viewport);
  await importBackup(page, url, reportBackup(['2026-09-01T00:00:00Z', '2026-09-10T00:00:00Z', '2026-09-20T00:00:00Z']));
  await chooseFeminineReference(page);
  await page.evaluate(() => { location.hash = '#studio/take-3'; });
  const loaded = page.locator('#studio-top .va-reading__title').filter({ hasText: 'take-3.wav' });
  await agreeToRuntimeDownload(page, 'open', loaded);
  await expect(loaded).toBeVisible();
  await expect(page.locator(HERO_SCALES)).toHaveCount(3);
}

// Home after openFoldReading, with its three standings and its Next row.
export async function openFoldHome(page, url, viewport) {
  await openFoldReading(page, url, viewport);
  await page.evaluate(() => { location.hash = '#home'; });
  await expect(page.locator('#home-view .va-standing')).toHaveCount(3);
  await expect(page.locator('#home-view .va-next').getByRole('button', { name: /^Start / })).toBeVisible();
}

// Turns the Reference ranges switch named `name` on or off, as a person does, and waits for the
// page drawn again with or without the ranges' `caption`. Pressing a switch low on the page
// scrolls to it, so the page goes back to the top and waits for the header to leave its Scrolled
// state, which it does in a later frame.
async function showReferences(page, name, caption, on) {
  const references = page.getByRole('switch', { name, exact: true });
  if (await references.getAttribute('aria-checked') !== String(on)) await references.click();
  await expect(references).toHaveAttribute('aria-checked', String(on));
  await expect(page.getByText(caption, { exact: false })).toHaveCount(on ? 1 : 0);
  await page.evaluate(() => window.scrollTo({ top: 0, behavior: 'instant' }));
  await expect(page.locator('html')).toHaveAttribute('data-header', 'rest');
}

// The reading's switch, and on a phone the one at the foot of Home.
export const showReadingReferences = (page, on) =>
  showReferences(page, 'Reference ranges', 'Reference ranges, shaded light to dark: masculine, androgynous, feminine.', on);
export const showHomeReferences = (page, on) =>
  showReferences(page, 'Reference ranges on Home', 'The grey steps are reference ranges', on);

// At the top of the page, each of `parts` ([name, selector, index]) whose bottom edge is under the
// top edge of `bar`, with the overrun in px.
const overruns = (page, bar, parts) => page.evaluate(([bar, parts]) => {
  window.scrollTo({ top: 0, behavior: 'instant' });
  const edge = document.querySelector(bar).getBoundingClientRect().top;
  const px = value => `${value.toFixed(1)} px`;
  return parts.flatMap(([name, selector, index]) => {
    const node = document.querySelectorAll(selector)[index];
    if (!node) return [`${name} is missing`];
    const { bottom } = node.getBoundingClientRect();
    return bottom > edge + 0.5 ? [`${name} ends at ${px(bottom)}, ${px(bottom - edge)} under the top of ${bar} at ${px(edge)}`] : [];
  });
}, [bar, parts]);

// Home's fold: the Next row's Start button and the three standings end above the tab bar.
export const homeFoldProblems = page => overruns(page, 'body > nav.va-tabbar', [
  ["the Next row's Start button", '#home-view .va-next .va-btn', 0],
  ...[0, 1, 2].map(index => [`standing ${index + 1}`, '#home-view .va-standing', index]),
]);

// The Studio reading's fold: the headline, the provenance and the three hero scales end above the
// player docked on the tab bar.
export const readingFoldProblems = page => overruns(page, '.va-player', [
  ['the headline', '.va-reading__headline', 0],
  ['the provenance', '.va-reading__provenance', 0],
  ...[0, 1, 2].map(index => [`hero scale ${index + 1}`, HERO_SCALES, index]),
]);

// From the top of the page, scrolls the third hero scale into view at the end of the viewport, as
// a scroll into view or a focus move does. The page must scroll, the header must leave the scale
// clear, and the scroll must stop with the scale on the player: the page's bottom scroll padding is
// the docked player and the tab bar, which sits on the viewport's bottom edge.
export const thirdScaleRevealProblems = page => page.evaluate(selector => {
  window.scrollTo({ top: 0, behavior: 'instant' });
  const scale = document.querySelectorAll(selector)[2];
  scale.scrollIntoView({ block: 'end', behavior: 'instant' });
  const box = scale.getBoundingClientRect();
  const header = document.querySelector('body > header.va-header').getBoundingClientRect();
  const player = document.querySelector('.va-player').getBoundingClientRect();
  const tabs = document.querySelector('body > nav.va-tabbar').getBoundingClientRect();
  const px = value => `${value.toFixed(1)} px`;
  const problems = [];
  if (window.scrollY === 0) problems.push('the page does not scroll to reveal the third hero scale');
  if (box.top < header.bottom - 0.5) problems.push(`the third hero scale starts at ${px(box.top)}, under the header, which ends at ${px(header.bottom)}`);
  const padding = tabs.bottom - box.bottom;
  const bars = player.height + tabs.height;
  // A scroll stops on a whole pixel and the scale's edge can fall between two, so the padding can be
  // off by up to 1 px.
  if (Math.abs(padding - bars) >= 1) problems.push(`the bottom scroll padding is ${px(padding)}, not the player and the tab bar's ${px(bars)}`);
  return problems;
}, HERO_SCALES);
