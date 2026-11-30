import assert from 'node:assert/strict';
import test from 'node:test';
import { runInNewContext } from 'node:vm';
import { followedJob } from '../../web/app/studio/reading-machine';
import { moduleCode } from './realtime-ui-fixture.mjs';

async function machineOptions(path, create, ...args) {
  const sandbox = {};
  runInNewContext(
    await moduleCode(path, {
      '../shared/machine': 'export const createMachine = options => options;',
    }),
    sandbox
  );
  return sandbox.subject[create](...args);
}

test('a re-analysis event leaves an unknown reading state in place', async () => {
  const { step } = await machineOptions('web/app/studio/reading-machine.ts', 'readingMachine', {});
  const state = { kind: 'unexpected' };
  assert.equal(step(state, { type: 'reanalyze', id: 'recording' }), state);
  assert.equal(step(state, { type: 'rerun-started', jobId: 'job' }), state);
  assert.equal(step(state, { type: 'rerun-failed' }), state);
});

test('reloading an unknown reading state leaves it in place', async () => {
  const { step } = await machineOptions('web/app/studio/reading-machine.ts', 'readingMachine', {});
  const state = { kind: 'unexpected' };
  assert.equal(step(state, { type: 'reload' }), state);
});

test('an unknown saved take state starts no effects', async () => {
  const { scopes } = await machineOptions(
    'web/app/practice/saved-take-machine.ts',
    'createSavedTakeMachine',
    () => {}
  );
  assert.deepEqual(Array.from(scopes({ kind: 'unexpected' })), []);
});

test('an unknown editing state starts no effects', async () => {
  const { scopes } = await machineOptions(
    'web/app/studio/editing-machine.ts',
    'editingMachine',
    null,
    async () => null
  );
  assert.deepEqual(Array.from(scopes({ kind: 'unexpected' })), []);
});

test('an unknown reading state has no job to cancel', () => {
  assert.equal(followedJob({ kind: 'unexpected' }), null);
});
