import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import test from 'node:test';

const tokensPath = resolve(import.meta.dirname, '../../src/vocal_analyzer/web/static/tokens.css');

function themeTokens(css, theme) {
  const block = css.match(new RegExp(`\\[data-theme="${theme}"\\]\\s*\\{([^}]*)\\}`));
  assert.ok(block, `no [data-theme="${theme}"] block`);
  const body = block[1].replace(/\/\*[\s\S]*?\*\//g, '');
  return Object.fromEntries([...body.matchAll(/(--[\w-]+):\s*([^;]+);/g)].map(([, name, value]) => [name, value.trim()]));
}

function luminance(hex) {
  const channels = hex.slice(1).match(/../g).map((pair) => parseInt(pair, 16) / 255);
  const [r, g, b] = channels.map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function contrast(a, b) {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

test('contrast helper matches the WCAG extremes', () => {
  assert.equal(contrast('#000000', '#ffffff'), 21);
  assert.equal(contrast('#777777', '#777777'), 1);
});

for (const theme of ['dark', 'light']) {
  test(`${theme} theme classification colours reach WCAG AA on its surfaces`, async () => {
    const tokens = themeTokens(await readFile(tokensPath, 'utf8'), theme);
    for (const name of ['--class-masculine', '--class-androgynous', '--class-feminine']) {
      for (const surface of ['--ink', '--raise']) {
        assert.match(tokens[name] ?? '', /^#[0-9a-f]{6}$/i, `${theme} ${name} is not a hex colour`);
        const ratio = contrast(tokens[name], tokens[surface]);
        assert.ok(ratio >= 4.5, `${theme} ${name} ${tokens[name]} on ${surface} ${tokens[surface]} is ${ratio.toFixed(2)}:1`);
      }
    }
  });
}
