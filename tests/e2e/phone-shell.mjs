// The phone shell's checks for phone-layout.spec.mjs: the header and tab bar controls each
// route is checked with, and the shell's own placement rules. `window.e2eName`, which names an
// element in a problem, is installed by defineElementNames in phone-page.mjs.
import { expect } from '@playwright/test';

// The phone shell in a header state: at rest, the header (wordmark and theme toggle) and the tab
// bar; on a reading, Back to Recordings in the wordmark's place; while a Practice take runs, the
// header's feedback chip alone, with the transport in the tab bar's place; in the recap, the
// header at rest with the recap's action bar in the tab bar's place.
const shellHeader = (page) => page.locator('body > header.va-header');
export const shell = (page, state = 'rest', backTo = 'Recordings') => {
  const header = shellHeader(page);
  const tabs = page.locator('body > nav.va-tabbar');
  const theme = [
    'header theme toggle',
    header.getByRole('button', { name: /^Switch to (light|dark) theme$/ }),
  ];
  if (state === 'running')
    return [['header feedback chip', header.getByRole('button', { name: /^Feedback: / })]];
  const top = [
    state === 'back'
      ? ['header Back', header.getByRole('button', { name: `Back to ${backTo}`, exact: true })]
      : ['header wordmark', header.getByRole('link', { name: 'Vocal Analyzer', exact: true })],
    theme,
  ];
  if (state === 'recap') return top;
  return [
    ...top,
    ...['Practice', 'Recordings', 'Progress', 'Settings'].map((name) => [
      `${name} tab`,
      tabs.getByRole('link', { name, exact: true }),
    ]),
  ];
};

// Shell controls under the 44 x 44 px target or outside the viewport, measured at the top of
// the page, where the header is at rest.
export const shellControlProblems = (page) =>
  page.evaluate(() => {
    const name = window.e2eName;
    const problems = [];
    for (const control of document.querySelectorAll(
      'body > header.va-header :is(a, button), body > nav.va-tabbar :is(a, button)'
    )) {
      if (!control.checkVisibility({ visibilityProperty: true })) continue;
      const box = control.getBoundingClientRect().toJSON();
      // A chip is drawn 28 px tall; its ::after reaches the 44 px a finger presses.
      if (control.classList.contains('va-chip'))
        box.height -= 2 * parseFloat(getComputedStyle(control, '::after').top);
      if (box.width < 43.5 || box.height < 43.5)
        problems.push(
          `${name(control)} is ${Math.round(box.width)} x ${Math.round(box.height)} px, under 44 x 44`
        );
      if (
        box.left < 0 ||
        box.top < 0 ||
        box.right > document.documentElement.clientWidth ||
        box.bottom > window.innerHeight
      ) {
        problems.push(`${name(control)} reaches outside the viewport`);
      }
    }
    return problems;
  });

// Scrolled to the end, the lowest content of the page ends above the tab bar, or above what takes
// the tab bar's place: Practice's transport, or the recap's action bar.
export const hiddenUnderTabBar = (page) =>
  page.evaluate(() => {
    window.scrollTo({ top: document.documentElement.scrollHeight, behavior: 'instant' });
    const bar = [
      ...document.querySelectorAll(
        'body > nav.va-tabbar:not([hidden]), .va-action-bar, .va-transport[data-docked]'
      ),
    ]
      .find((node) => node.checkVisibility({ visibilityProperty: true }))
      .getBoundingClientRect();
    const content = [...document.body.querySelectorAll('*')].filter(
      (node) =>
        !node.closest('body > header, body > nav.va-tabbar, .va-transport, .va-action-bar') &&
        !['fixed', 'sticky'].includes(getComputedStyle(node).position) &&
        node.checkVisibility({ visibilityProperty: true }) &&
        node.getBoundingClientRect().height > 0
    );
    const lowest = content.reduce((low, node) =>
      node.getBoundingClientRect().bottom > low.getBoundingClientRect().bottom ? node : low
    );
    const bottom = lowest.getBoundingClientRect().bottom;
    return bottom > bar.top + 1
      ? [
          `the page's last content (${window.e2eName(lowest)}) ends at ${Math.round(bottom)} px, under the tab bar at ${Math.round(bar.top)} px`,
        ]
      : [];
  });

// Back at the top of the page, where the header is in `state` again: at rest, Back on a reading, or
// still Running while a take runs. The recap's header is at rest.
export async function scrollToTop(page, state = 'rest') {
  await page.evaluate(() => window.scrollTo({ top: 0, behavior: 'instant' }));
  await expect(shellHeader(page)).toHaveAttribute('data-state', state === 'recap' ? 'rest' : state);
}
