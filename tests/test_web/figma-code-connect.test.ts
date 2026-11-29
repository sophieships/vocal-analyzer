import assert from 'node:assert/strict';
import { globSync, readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import test, { before } from 'node:test';
import { transform, type Selector } from 'lightningcss';

import { readTokensCss } from './token-contrast.mjs';

const root = resolve(import.meta.dirname, '../..');
const read = (path: string) => readFileSync(resolve(root, path), 'utf8');
const bundle = 'src/vocal_analyzer/web/static/dist/app.css';
const encoder = new TextEncoder();
const selectors = new Set<string>();

function collectClasses(selector: Selector) {
  for (const part of selector) {
    if (part.type === 'class') selectors.add(part.name);
    if ('selectors' in part) part.selectors?.forEach(collectClasses);
    if ('selector' in part && part.selector) collectClasses(part.selector);
    if ('of' in part) part.of?.forEach(collectClasses);
  }
}

before(async () => {
  for (const [filename, css] of [['app.css', read(bundle)], ['tokens.css', await readTokensCss()]]) {
    transform({ filename, code: encoder.encode(css), visitor: { Selector: collectClasses } });
  }
});

test('classes shown in Code Connect examples have shipped selectors', () => {
  const missing = new Set<string>();
  for (const path of globSync('**/*.figma.ts', { cwd: root, exclude: ['**/node_modules'] })) {
    const source = read(path);
    // Examples use literal class attributes or DOM builder options. Selector calls
    // can also point to a class in the builder's output.
    for (const [, classes] of source.matchAll(/\bclass(?:Name)?\s*(?:=|:)\s*["']([^"'\n]*)["']/g)) {
      assert.doesNotMatch(classes, /\$\{/, `${path}: use literal class names in the example`);
      for (const name of classes.split(/\s+/).filter(Boolean)) {
        if (!selectors.has(name)) missing.add(`${path}: .${name}`);
      }
    }
    for (const [, selector] of source.matchAll(/\bquerySelector(?:All)?\(["']([^"'\n]*)["']\)/g)) {
      for (const [, name] of selector.matchAll(/\.([\w-]+)/g)) {
        if (!selectors.has(name)) missing.add(`${path}: .${name}`);
      }
    }
  }
  assert.equal(missing.size, 0, `Code Connect classes missing from shipped CSS:\n${[...missing].sort().join('\n')}`);
});
