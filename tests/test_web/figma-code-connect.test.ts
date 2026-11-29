import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { globSync, readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { resolve } from 'node:path';
import test, { before } from 'node:test';
import { transform, type Selector } from 'lightningcss';
import ts from 'typescript';

import { readTokensCss } from './token-contrast.mjs';

const { JSDOM } = createRequire(resolve(import.meta.dirname, '../web_golden/package.json'))('jsdom');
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

const interpolation = '__FIGMA_INTERPOLATION__';

function visit(node: ts.Node, inspect: (node: ts.Node) => void) {
  inspect(node);
  node.forEachChild(child => visit(child, inspect));
}

function snippetText(template: ts.TemplateLiteral) {
  if (ts.isNoSubstitutionTemplateLiteral(template)) return template.text;
  return template.head.text + template.templateSpans.map(span => interpolation + span.literal.text).join('');
}

function collectBuilderClasses(snippet: string, add: (names: string) => void) {
  function literal(value: ts.Expression | undefined) {
    assert.ok(value && ts.isStringLiteralLike(value), 'use literal class names and selectors in Code Connect examples');
    assert.ok(!value.text.includes(interpolation), 'use literal class names and selectors in Code Connect examples');
    return value.text;
  }
  visit(ts.createSourceFile('example.ts', snippet, ts.ScriptTarget.Latest, true), node => {
    if (ts.isPropertyAssignment(node) && (ts.isIdentifier(node.name) || ts.isStringLiteral(node.name))
        && ['class', 'className'].includes(node.name.text)) {
      add(literal(node.initializer));
    }
    if (!ts.isCallExpression(node) || !ts.isPropertyAccessExpression(node.expression)) return;
    const method = node.expression.name.text;
    if (method === 'querySelector' || method === 'querySelectorAll') {
      const selector = literal(node.arguments[0]);
      for (const [, name] of selector.matchAll(/\.([\w-]+)/g)) add(name);
    }
  });
}

function missingClasses(source: string, known: ReadonlySet<string>) {
  const missing = new Set<string>();
  function add(classes: string) {
    assert.ok(!classes.includes(interpolation), 'use literal class names in Code Connect examples');
    for (const name of classes.split(/\s+/).filter(Boolean)) {
      if (!known.has(name)) missing.add(name);
    }
  }
  visit(ts.createSourceFile('template.figma.ts', source, ts.ScriptTarget.Latest, true), node => {
    if (!ts.isTaggedTemplateExpression(node) || !ts.isPropertyAccessExpression(node.tag)
        || !ts.isIdentifier(node.tag.expression) || node.tag.expression.text !== 'figma') return;
    const snippet = snippetText(node.template).trimStart();
    if (snippet.startsWith('<')) {
      const fragment: DocumentFragment = JSDOM.fragment(snippet);
      for (const element of fragment.querySelectorAll('[class]')) add(element.getAttribute('class')!);
    } else {
      collectBuilderClasses(snippet, add);
    }
  });
  return missing;
}

const makeCommands = (target: string) => execFileSync('make', ['-n', target], { cwd: root, encoding: 'utf8' });

test('standalone Node tests build only CSS', () => {
  const standalone = makeCommands('web-test');
  assert.doesNotMatch(standalone, /npm run build|vite build/);
  assert.match(standalone, /npm run css/);
  assert.match(standalone, /tsx --test/);
});

test('the CI browser module test step reuses the existing build', () => {
  const target = read('.github/workflows/ci.yml').match(
    /- name: Test browser application modules\n(?:[ \t]+if:[^\n]+\n)?[ \t]+run: make ([a-z-]+)\s*\n/,
  )?.[1];
  assert.ok(target, 'expected a Make target for the browser module tests');
  const built = makeCommands(target);
  assert.doesNotMatch(built, /npm run (?:build|css)|vite build/);
  assert.match(built, /tsx --test/);
});

test('a missing selector is reported for unquoted markup, builder options and selector calls', () => {
  const template = 'figma.code`<p class=lost-label>Listen for</p>`; '
    + 'figma.code`el("p", { class: "panel lost-panel" }).querySelector(".lost-text")`;';
  assert.deepEqual([...missingClasses(template, new Set(['panel']))].sort(), ['lost-label', 'lost-panel', 'lost-text']);
});

test('classes shown in Code Connect examples have shipped selectors', () => {
  const missing: string[] = [];
  for (const path of globSync('**/*.figma.ts', { cwd: root, exclude: ['**/node_modules'] })) {
    for (const name of missingClasses(read(path), selectors)) missing.push(`${path}: .${name}`);
  }
  assert.equal(missing.length, 0, `Code Connect classes missing from shipped CSS:\n${missing.sort().join('\n')}`);
});

test('redesign spec names components outside the naming convention section', () => {
  const mentions: string[] = [];
  const classes = new Set<string>();
  for (const path of globSync('docs/design/redesign/**/*.md', { cwd: root }).sort()) {
    let namingLevel = 0;
    for (const [index, line] of read(path).split('\n').entries()) {
      const heading = line.match(/^(#{1,6})\s+(.+?)\s*$/);
      if (heading && heading[1].length <= namingLevel) namingLevel = 0;
      if (heading?.[2] === 'Naming convention') namingLevel = heading[1].length;
      if (namingLevel) continue;
      for (const [, , span] of line.matchAll(/(\x60+)([^\x60]+)\1/g)) {
        const name = span.match(/^\.?([\w-]+)$/)?.[1];
        if (!name || !selectors.has(name)) continue;
        classes.add(name);
        mentions.push(`${path}:${index + 1}: .${name}`);
      }
    }
  }
  assert.equal(mentions.length, 0,
    `${mentions.length} CSS class mentions (${classes.size} distinct) in the redesign spec:\n${mentions.join('\n')}`);
});
