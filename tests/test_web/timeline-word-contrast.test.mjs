// The Studio timeline's current word: --text-1 on --accent-fill at 22 % laid over the
// --surface-0 canvas (timeline-palette.ts wordCurrent). Text needs 4.5:1. The expected
// ratios were worked out by hand from the hex values: dark #f1eff4 on (68.6, 67.4, 73.2)
// and light #1b1a21 on (194.7, 193.7, 199.1).
import assert from 'node:assert/strict';
import test from 'node:test';

import { composite, contrast, parseColor, readTokensCss, themeTokens } from './token-contrast.mjs';

const EXPECTED = { dark: 8.52, light: 9.72 };

for (const theme of ['dark', 'light']) {
  test(`${theme} theme current word text reads at ${EXPECTED[theme]}:1 on its highlight`, async () => {
    const tokens = themeTokens(await readTokensCss(), theme);
    const [r, g, b] = parseColor(tokens['--accent-fill']);
    const highlight = composite([r, g, b, 0.22], parseColor(tokens['--surface-0']));
    const ratio = contrast(parseColor(tokens['--text-1']), highlight);
    assert.ok(
      Math.abs(ratio - EXPECTED[theme]) < 0.006,
      `${theme} current word: ${ratio.toFixed(2)}:1`
    );
    assert.ok(ratio >= 4.5, `${theme} current word is under 4.5:1`);
  });
}
