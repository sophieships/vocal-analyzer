import assert from 'node:assert/strict';
import test from 'node:test';

import { contrast, parseColour, readTokensCss, themeTokens } from './token-contrast.mjs';

test('contrast helper matches the WCAG extremes', () => {
  assert.equal(contrast(parseColour('#000000'), parseColour('#ffffff')), 21);
  assert.equal(contrast(parseColour('#777777'), parseColour('#777777')), 1);
});

for (const theme of ['dark', 'light']) {
  test(`${theme} theme classification colours reach WCAG AA on its surfaces`, async () => {
    const tokens = themeTokens(await readTokensCss(), theme);
    for (const name of ['--class-masculine', '--class-androgynous', '--class-feminine']) {
      for (const surface of ['--ink', '--raise']) {
        assert.match(tokens[name] ?? '', /^#[0-9a-f]{6}$/i, `${theme} ${name} is not a hex colour`);
        const ratio = contrast(parseColour(tokens[name]), parseColour(tokens[surface]));
        assert.ok(ratio >= 4.5, `${theme} ${name} ${tokens[name]} on ${surface} ${tokens[surface]} is ${ratio.toFixed(2)}:1`);
      }
    }
  });
}
