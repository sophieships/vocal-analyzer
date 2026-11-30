import assert from 'node:assert/strict';
import test from 'node:test';
import { ESLint } from 'eslint';

const eslint = new ESLint();

test('lifecycle factories use createMachine and the exemption applies only to the surveyed factory', async () => {
  const [result] = await eslint.lintText(
    [
      'import { createMachine, createMachine as makeMachine } from "./shared/machine";',
      'function createSessionMachine() { return {}; }',
      'function createPanelMachine() { return {}; }',
      'const createOtherMachine = () => ({});',
      'function createTimerMachine() { return createMachine({ initial: 0, step: (state: number) => state }); }',
      'const createAliasedMachine = () => makeMachine({ initial: 0, step: (state: number) => state });',
      'function createShadowedMachine(makeMachine: () => object) { return makeMachine(); }',
      'function createPanel() { return {}; }',
    ].join('\n'),
    { filePath: 'web/app/session-plan-logic.ts' }
  );

  assert.equal(result.fatalErrorCount, 0);
  const factoryLines = result.messages
    .filter(({ ruleId }) => ruleId === 'frontend/require-machine-factory')
    .map(({ line }) => line);
  assert.deepEqual(factoryLines, [3, 4, 7]);
});

test('separate handlers cannot write different modes or guard opposing flags in a new file', async () => {
  const [result] = await eslint.lintText(
    [
      'let phase: "idle" | "recording" = "idle";',
      'export function start() { phase = "recording"; }',
      'export function stop() { phase = "idle"; }',
      'let running = false;',
      'export function begin() { if (!running) running = true; }',
      'export function end() { if (running) running = false; }',
    ].join('\n'),
    { filePath: 'web/app/legacy-lifecycle-probe.mts' }
  );

  assert.equal(result.fatalErrorCount, 0);
  assert.deepEqual(
    result.messages.map(({ ruleId, line }) => [ruleId, line]),
    [
      ['frontend/no-implicit-lifecycle', 1],
      ['frontend/no-implicit-lifecycle', 4],
    ]
  );
});

test('a new lifecycle can keep the transition state local to createMachine', async () => {
  const [result] = await eslint.lintText(
    [
      'import { createMachine } from "./shared/machine";',
      'export function createRecordingMachine() {',
      '  return createMachine({',
      '    initial: "idle",',
      '    step(_state, event) {',
      '      let next = "idle";',
      '      if (event === "start") next = "recording";',
      '      return next;',
      '    },',
      '    scopes: () => [],',
      '    enter: () => {},',
      '  });',
      '}',
    ].join('\n'),
    { filePath: 'web/app/explicit-lifecycle-probe.mts' }
  );

  assert.deepEqual(result.messages, []);
});
