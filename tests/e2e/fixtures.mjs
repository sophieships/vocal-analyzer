// The Playwright `test` every spec here uses. A new browser context starts on a profile with no
// goal chosen, where first run covers every page, so each context records that first run was
// skipped before the page loads and a spec opens the page it names. first-run.spec.mjs sets
// `firstRun: true` to meet first run itself.
import { expect, test as base } from '@playwright/test';

export { expect };

// Runs in every frame before the page's scripts; a frame without storage (about:blank) has
// nothing to skip.
export function skipFirstRun() {
  try {
    localStorage.setItem('va-first-run', 'skipped');
  } catch {}
}

export const test = base.extend({
  firstRun: [false, { option: true }],
  context: async ({ context, firstRun }, use) => {
    if (!firstRun) await context.addInitScript(skipFirstRun);
    await use(context);
  },
});
