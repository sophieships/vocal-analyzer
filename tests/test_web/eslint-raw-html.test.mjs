import assert from 'node:assert/strict';
import test from 'node:test';
import { ESLint } from 'eslint';

const eslint = new ESLint();

test('frontend lint rejects HTML properties in object literals and allows text and stream writes', async () => {
  const [result] = await eslint.lintText(
    [
      'node.innerHTML = markup;',
      'node["outerHTML"] = markup;',
      'node.insertAdjacentHTML("beforeend", markup);',
      'Object.assign(node, { innerHTML: markup });',
      'Object.assign(node, attrs, { ["outerHTML"]: markup });',
      'const htmlAttrs = { innerHTML: markup };',
      'Object.assign(node, htmlAttrs);',
      'const preview = { outerHTML: markup };',
      'iframe.contentDocument?.write(markup);',
      'node["ownerDocument"]["writeln"](markup);',
      'document.write(markup);',
      'globalThis["document"]["write"](markup);',
      'Object.assign(node, { textContent: markup });',
      'const textAttrs = { textContent: markup };',
      'Object.assign(node, textAttrs);',
      'stream.write(markup);',
    ].join('\n'),
    { filePath: 'web/raw-html-probe.js' }
  );

  assert.equal(result.fatalErrorCount, 0);
  assert.deepEqual(
    result.messages.map((message) => message.line),
    [1, 2, 3, 4, 5, 6, 8, 9, 10, 11, 12]
  );
});

test('typed frontend lint rejects document aliases and allows writable streams', async () => {
  const [result] = await eslint.lintText(
    [
      'export function render(doc: Document | null, stream: WritableStreamDefaultWriter<string>) {',
      '  doc?.["write"]("<p>Example</p>");',
      '  void stream.write("Example");',
      '}',
    ].join('\n'),
    { filePath: 'web/app/page-outline.ts' }
  );

  assert.equal(result.fatalErrorCount, 0);
  assert.deepEqual(
    result.messages.map((message) => message.line),
    [2]
  );
});
