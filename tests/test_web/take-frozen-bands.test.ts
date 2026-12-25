// The bands a take is scored against: the ones it started with, until its recap is resolved, even
// when the goal is reloaded or changed meanwhile (web/app/practice/goal-bands.ts).
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { resolve } from 'node:path';
import test from 'node:test';
import type { PracticeState } from '../../web/app/practice/types';
import { context } from './take-context-fixture';

const { JSDOM } = createRequire(resolve(import.meta.dirname, '../web_golden/package.json'))(
  'jsdom'
);
const { window } = new JSDOM('<body></body>', { url: 'http://localhost/' });
Object.assign(globalThis, { window, document: window.document });

// The fixture take started with a 165–255 Hz pitch goal, upward; the goal has since changed.
const changed = {
  target: { low: 90, high: 155, direction: 'down' },
  resonanceTarget: { low: 990, high: 1100 },
  takeResonanceTarget: { low: 1175, high: 1300 },
  takeDefinition: null,
};

test('a goal changed during a take leaves both of its bands alone', async () => {
  const { takeBands } = await import('../../web/app/practice/goal-bands');
  const state = { ...changed, take: context() } as PracticeState;
  assert.deepEqual(takeBands(state), {
    target: { low: 165, high: 255, direction: 'up' },
    resonanceTarget: { low: 1175, high: 1300 },
  });
});

test('without a take the bands are the current goal', async () => {
  const { takeBands } = await import('../../web/app/practice/goal-bands');
  const state = { ...changed, take: null } as PracticeState;
  assert.deepEqual(takeBands(state), {
    target: { low: 90, high: 155, direction: 'down' },
    resonanceTarget: { low: 990, high: 1100 },
  });
});
