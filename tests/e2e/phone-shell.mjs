// The phone shell's checks for phone-layout.spec.mjs: the header and tab bar controls each
// route is checked with, and the shell's own placement rules. `window.e2eName`, which names an
// element in a problem, is installed by phone-layout.spec.mjs.
import { expect } from '@playwright/test';

// The phone shell: the header at rest (wordmark and theme toggle) and the tab bar.
const shellHeader = page => page.locator('body > header.va-header');
// The shell's controls with the header in `state` at the top of the page: the wordmark at rest, or
// Back to the library on a Studio reading.
export const shell = (page, state = 'rest') => {
  const header = shellHeader(page);
  const tabs = page.locator('body > nav.va-tabbar');
  return [
    state === 'back'
      ? ['header Back', header.getByRole('button', { name: 'Back to Library', exact: true })]
      : ['header wordmark', header.getByRole('link', { name: 'Vocal Analyzer', exact: true })],
    ['header theme toggle', header.getByRole('button', { name: /^Switch to (light|dark) theme$/ })],
    ...['Home', 'Studio', 'Settings'].map(name => [`${name} tab`, tabs.getByRole('link', { name, exact: true })]),
    ['action circle', tabs.getByRole('button', { name: /^(Practice|Start a take)$/ })],
  ];
};

// Shell controls under the 44 x 44 px target or outside the viewport, measured at the top of
// the page, where the header is at rest.
export const shellControlProblems = page => page.evaluate(() => {
  const name = window.e2eName;
  const problems = [];
  for (const control of document.querySelectorAll('body > header.va-header :is(a, button), body > nav.va-tabbar :is(a, button)')) {
    if (!control.checkVisibility({ visibilityProperty: true })) continue;
    const box = control.getBoundingClientRect();
    if (box.width < 43.5 || box.height < 43.5) problems.push(`${name(control)} is ${Math.round(box.width)} x ${Math.round(box.height)} px, under 44 x 44`);
    if (box.left < 0 || box.top < 0 || box.right > document.documentElement.clientWidth || box.bottom > window.innerHeight) {
      problems.push(`${name(control)} reaches outside the viewport`);
    }
  }
  return problems;
});

// Scrolled to the end, the lowest content of the page ends above the tab bar.
export const hiddenUnderTabBar = page => page.evaluate(() => {
  window.scrollTo({ top: document.documentElement.scrollHeight, behavior: 'instant' });
  const bar = document.querySelector('body > nav.va-tabbar').getBoundingClientRect();
  const content = [...document.body.querySelectorAll('*')].filter(node => !node.closest('body > header, body > nav.va-tabbar')
    && !['fixed', 'sticky'].includes(getComputedStyle(node).position)
    && node.checkVisibility({ visibilityProperty: true }) && node.getBoundingClientRect().height > 0);
  const bottom = Math.max(...content.map(node => node.getBoundingClientRect().bottom));
  return bottom > bar.top + 1 ? [`the page's last content ends at ${Math.round(bottom)} px, under the tab bar at ${Math.round(bar.top)} px`] : [];
});

// Back at the top of the page, where the header is in `state` again: at rest, or Back on a reading.
export async function scrollToTop(page, state = 'rest') {
  await page.evaluate(() => window.scrollTo({ top: 0, behavior: 'instant' }));
  await expect(shellHeader(page)).toHaveAttribute('data-state', state);
}
