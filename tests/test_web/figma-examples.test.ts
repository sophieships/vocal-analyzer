import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { resolve } from 'node:path';
import test from 'node:test';
import { runInNewContext } from 'node:vm';
import ts from 'typescript';

import { iconButton } from '../../web/app/components/button';
import { rating } from '../../web/app/components/rating';
import { recapScales } from '../../web/app/practice/recap-scales';
import { el } from '../../web/app/shared/dom-helpers';

const { JSDOM } = createRequire(resolve(import.meta.dirname, '../web_golden/package.json'))(
  'jsdom'
);
const { window } = new JSDOM('<body></body>');
const document: Document = window.document;
Object.assign(globalThis, { document });

const app = resolve(import.meta.dirname, '../../web/app');
function render(path: string, properties: Record<string, string | boolean | null> = {}) {
  const emit =
    (language: string) =>
    (parts: TemplateStringsArray, ...values: unknown[]) => ({
      language,
      text: parts.reduce((text, part, i) => text + (i ? String(values[i - 1]) : '') + part, ''),
      toString() {
        return this.text;
      },
    });
  const figma = {
    code: emit('code'),
    html: emit('html'),
    selectedInstance: {
      getString: (key: string) => properties[key],
      getEnum: (key: string, mapping: Record<string, unknown>) => mapping[String(properties[key])],
      getBoolean: (key: string) => properties[key] === true,
      getInstanceSwap: (key: string) =>
        properties[key]
          ? {
              type: 'INSTANCE',
              hasCodeConnect: () => true,
              executeTemplate: () => ({ metadata: { props: { name: properties[key] } } }),
            }
          : null,
    },
  };
  const source = readFileSync(resolve(app, path), 'utf8');
  const { outputText } = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS },
  });
  const exports: { default?: { example: { language: string; text: string } } } = {};
  runInNewContext(outputText, { exports, require: () => ({ __esModule: true, default: figma }) });
  return exports.default!.example;
}

// Each snippet runs in its own context, so the `const` names of repeated snippets never collide.
// TypeScript starts every script with "use strict", which would otherwise be the completion value
// of a snippet that holds only a comment.
function execute<T>(source: string, scope: Record<string, unknown>) {
  const script = ts.transpile(source).replace(/^"use strict";\n/, '');
  return runInNewContext(script, { ...scope }) as T;
}

test('the Standing example uses the recap label and display unit for Resonance', () => {
  const { text } = render('practice/standing.figma.ts', {
    Metric: 'Resonance',
    Status: 'In',
    'Show delta': false,
  });
  const input = {
    medianPitch: 180,
    medianDispersion: null,
    pitchBand: { low: 170, high: 200 },
    pitchRange: 'your band',
    resonanceBand: { low: 1000, high: 1200 },
    margins: { pitch: 1, resonance: 0.5 },
    resonanceUnit: 'vtl_cm',
  };
  const scope = { recapScales, insideValue: 1100, input };
  const node = execute<HTMLElement>(text, scope);
  assert.equal(node.querySelector('.bs-label')?.textContent, 'Median live resonance');
  assert.equal(node.querySelector('.bs-value')?.textContent, '15.9 cm');
  assert.equal(node.querySelector('.va-status-pill')?.textContent, 'inside the target');
  assert.equal(execute(text, { ...scope, input: { ...input, resonanceBand: null } }), undefined);
});

test('Expressiveness has no Standing in the Practice recap', () => {
  const { text } = render('practice/standing.figma.ts', {
    Metric: 'Expressiveness',
    Status: 'In',
    'Show delta': true,
  });
  assert.match(text, /Practice recap covers Pitch and Median live resonance/);
  assert.equal(execute(text, {}), undefined);
});

test('Rating options show the visible numeral and keep independent native radio selections', () => {
  const form = document.createElement('form');
  const scope = {
    rating,
    question: 'How close did it sound?',
    low: 'Far from it',
    high: 'Very close',
    onRate: () => assert.fail('painting a rating must not commit it'),
  };
  for (const selected of ['True', 'True', 'False']) {
    const example = render('components/rating-option.figma.ts', { Selected: selected });
    form.append(execute<HTMLElement>(example.text, scope));
  }
  const labels = [...form.querySelectorAll('label')];
  assert.deepEqual(
    labels.map((label) => label.textContent),
    ['3', '3', '3']
  );
  const [first, second, third] = labels.map(
    (label) => label.querySelector<HTMLInputElement>('input[type="radio"]')!
  );
  assert.deepEqual([first.checked, second.checked, third.checked], [true, true, false]);
  assert.equal(first.getAttribute('checked'), null);
  assert.equal(first.getAttribute('aria-label'), '3 of 5');
});

test('the Icon Button example keeps its SVG when the swap is absent', () => {
  const { text } = render('components/button.figma.ts', {
    Label: 'Add recording',
    Style: 'Icon',
    Size: 'Default',
    State: 'Default',
    'Show icon': false,
  });
  const control = execute<HTMLElement>(text + '\ncontrol;', { iconButton, el, iconName: 'plus' });
  assert.equal(control.getAttribute('aria-label'), 'Add recording');
  assert.ok(control.querySelector('svg'));
});

test('the disabled Icon Button example type-checks and disables a native button', () => {
  const { text } = render('components/button.figma.ts', {
    Label: 'Add recording',
    Style: 'Icon',
    Size: 'Default',
    State: 'Disabled',
    'Show icon': true,
    Icon: 'plus',
  });
  const filename = resolve(app, 'components/figma-example.ts');
  const options: ts.CompilerOptions = {
    strict: true,
    noEmit: true,
    target: ts.ScriptTarget.ES2022,
    types: [],
    skipLibCheck: true,
  };
  const host = ts.createCompilerHost(options);
  const original = host.getSourceFile;
  host.getSourceFile = (path, ...args) =>
    path === filename
      ? ts.createSourceFile(path, `import { iconButton } from './button';\n${text}`, args[0])
      : original(path, ...args);
  const errors = ts.getPreEmitDiagnostics(ts.createProgram([filename], options, host));
  assert.deepEqual(
    errors.map((error) => ts.flattenDiagnosticMessageText(error.messageText, '\n')),
    []
  );
  const control = execute<HTMLButtonElement>(text + '\ncontrol;', {
    iconButton,
    HTMLButtonElement: window.HTMLButtonElement,
  });
  assert.equal(control.disabled, true);
});

test('the generic Code Connect renderer displays the Blind card HTML', () => {
  const example = render('practice/blind-card.figma.ts');
  assert.equal(example.language, 'code');
  assert.equal(
    JSDOM.fragment(example.text).querySelector('p')?.textContent,
    'Just you and your ear.'
  );
});
