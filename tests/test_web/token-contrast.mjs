// Reads theme colours from tokens.css and measures WCAG contrast between them.
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { resolve } from 'node:path';

const tokensPath = resolve(import.meta.dirname, '../../src/vocal_analyzer/web/static/tokens.css');

export async function readTokensCss() {
  return readFile(tokensPath, 'utf8');
}

// Every custom property a theme sets, from all of its blocks in file order
// (the shipped tokens first, the redesign tokens after them). Dark is also
// the bare `:root` theme.
export function themeTokens(css, theme) {
  const clean = css.replace(/\/\*[\s\S]*?\*\//g, '');
  const tokens = {};
  let found = false;
  for (const [, selectors, body] of clean.matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
    if (!selectors.includes(`[data-theme="${theme}"]`)) continue;
    found = true;
    for (const [, name, value] of body.matchAll(/(--[\w-]+):\s*([^;]+);/g)) tokens[name] = value.trim();
  }
  assert.ok(found, `no [data-theme="${theme}"] block`);
  return tokens;
}

// #rrggbb, rgba(r,g,b,a) or `transparent` as [r, g, b, a] with channels 0-255.
export function parseColour(value) {
  if (value === 'transparent') return [0, 0, 0, 0];
  const hex = value.match(/^#([0-9a-f]{6})$/i);
  if (hex) return [...hex[1].match(/../g).map((pair) => parseInt(pair, 16)), 1];
  const rgba = value.match(/^rgba\(([^)]+)\)$/);
  assert.ok(rgba, `${value} is not a colour this helper reads`);
  return rgba[1].split(',').map(Number);
}

// Source-over: a colour with alpha laid on an opaque backdrop.
export function composite(top, backdrop) {
  const [r, g, b, a] = top;
  return [r, g, b].map((c, i) => c * a + backdrop[i] * (1 - a)).concat(1);
}

function luminance([r, g, b]) {
  const [lr, lg, lb] = [r, g, b].map((c) => c / 255).map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
  return 0.2126 * lr + 0.7152 * lg + 0.0722 * lb;
}

export function contrast(a, b) {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}
