import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import { ESLint } from 'eslint';

const eslint = new ESLint();
const suppressionsText = await readFile('eslint-suppressions.json', 'utf8');
const suppressions = JSON.parse(suppressionsText);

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

test('the suppressions file holds only lifecycle counts that the metric can read', () => {
  for (const [file, rules] of Object.entries(suppressions)) {
    assert.deepEqual(Object.keys(rules), ['frontend/no-implicit-lifecycle'], file);
    const { count } = rules['frontend/no-implicit-lifecycle'];
    // The metric in .repo-gates.toml counts at most six sites per file.
    assert.ok(Number.isInteger(count) && count >= 1 && count <= 6, `${file}: ${count}`);
  }
  // ESLint writes this exact form; the metric cannot see a count that is spaced differently.
  assert.equal(suppressionsText, JSON.stringify(suppressions, null, 2));
});

test('a surveyed file keeps its existing lifecycles and fails on a new one', async () => {
  const suppressing = new ESLint({ applySuppressions: true });
  const newLifecycle = [
    'let phase = "idle";',
    'export function start() { phase = "recording"; }',
    'export function stop() { phase = "idle"; }',
  ].join('\n');
  const lifecycles = async (filePath, added = '') => {
    const source = await readFile(filePath, 'utf8');
    const [result] = await suppressing.lintText(`${source}\n${added}`, { filePath });
    assert.equal(result.fatalErrorCount, 0);
    return result.messages.filter(({ ruleId }) => ruleId === 'frontend/no-implicit-lifecycle');
  };

  const player = 'web/app/components/player.ts';
  assert.equal((await lifecycles(player)).length, 0);
  // ESLint reports every site of a file whose count is above its suppressed count.
  const suppressed = suppressions[player]?.['frontend/no-implicit-lifecycle'].count ?? 0;
  assert.equal((await lifecycles(player, newLifecycle)).length, suppressed + 1);

  const unsuppressed = 'web/app/settings-save.ts';
  assert.equal((await lifecycles(unsuppressed)).length, 0);
  assert.equal((await lifecycles(unsuppressed, newLifecycle)).length, 1);
});
