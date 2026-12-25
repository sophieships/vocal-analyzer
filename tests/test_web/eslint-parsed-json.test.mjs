import assert from 'node:assert/strict';
import test from 'node:test';
import { ESLint } from 'eslint';

const eslint = new ESLint();

for (const filePath of ['web/parsed-json-probe.ts', 'web/app/page-outline.ts']) {
  test(`lint rejects casts of parsed JSON and allows unknown in ${filePath}`, async () => {
    const [result] = await eslint.lintText(
      [
        'export const cast = JSON.parse(text) as { id: string };',
        'export const angled = <string[]>JSON.parse(text);',
        'export const checked: unknown = JSON.parse(text);',
        'export const widened = JSON.parse(text) as unknown;',
        'export const fallback = (JSON.parse(text) ?? {}) as { id: string };',
        'export const second = (text && JSON.parse(text)) as { id: string };',
        'export const awaited = (await JSON.parse(text)) as { id: string };',
        'export const asserted = JSON.parse(text)! as { id: string };',
        'export const angledFallback = <string[]>(JSON.parse(text) || []);',
        'export const widenedFallback = (JSON.parse(text) ?? {}) as unknown;',
      ].join('\n'),
      { filePath }
    );

    assert.equal(result.fatalErrorCount, 0);
    assert.deepEqual(
      result.messages
        .filter((message) => message.ruleId === 'no-restricted-syntax')
        .map((message) => message.line),
      [1, 2, 5, 6, 7, 8, 9]
    );
  });
}
