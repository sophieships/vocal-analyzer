import assert from 'node:assert/strict';
import test from 'node:test';
import { ESLint } from 'eslint';

test('lifecycle factories use createMachine and the exemption applies only to the surveyed factory', async () => {
  const eslint = new ESLint();
  const [result] = await eslint.lintText([
    'import { createMachine } from "./shared/machine";',
    'function createSessionMachine() { return {}; }',
    'function createPanelMachine() { return {}; }',
    'const createOtherMachine = () => ({});',
    'function createTimerMachine() { return createMachine({ initial: 0, step: (state: number) => state }); }',
    'function createPanel() { return {}; }',
  ].join('\n'), { filePath: 'web/app/session-plan-logic.ts' });

  assert.equal(result.fatalErrorCount, 0);
  assert.deepEqual(result.messages.map(message => message.line), [3, 4]);
});
