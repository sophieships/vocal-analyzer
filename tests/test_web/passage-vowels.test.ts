import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import test from 'node:test';
import { passageSummary } from '../../web/app/studio/passage-vowels';
import { savedAnalysis } from '../../web/app/worker/saved-analysis';
import { report } from './browser-application-fixture';
import { instantiate, request, speech } from './browser-saved-fixture';

const { JSDOM } = createRequire(new URL('../web_golden/package.json', import.meta.url))('jsdom');
Object.assign(globalThis, { document: new JSDOM('').window.document });

test('ordinary recordings stay unchanged and unverified readings explain the missing measurement', () => {
  assert.deepEqual(passageSummary(report), []);
  const [, message] = passageSummary({
    ...report,
    vowel_baseline: { status: 'unavailable', count: 2, matched: [] },
  });
  assert.match(message!.textContent!, /No verified vowels.*2 of 3/);
});

test('a reading left out of the baseline names the date or goal it was recorded with', () => {
  const [, message] = passageSummary({
    ...report,
    vowel_baseline: { status: 'outside_goal', count: 0, matched: [] },
  });
  assert.equal(
    message!.textContent,
    'Recorded before you chose your current goal, or with another goal, so it isn’t in this baseline.'
  );
});

test('a new browser reading explains why repeating the passage cannot advance the baseline', async () => {
  const { report: reading } = await savedAnalysis(
    { ...request('reading'), settings: { passage_text: 'Read this passage.' } },
    { samples: await speech(), sampleRate: 16000 },
    instantiate,
    () => {}
  );
  const [, message] = passageSummary({
    ...reading,
    vowel_baseline: { status: 'unavailable', count: 1, matched: [] },
  });
  assert.match(message!.textContent!, /browser can’t match vowels.*installed app.*1 of 3/);
});

test('the vowel table distinguishes measured frequencies from reportable changes', () => {
  const nodes = passageSummary({
    ...report,
    vowel_baseline: {
      status: 'comparison',
      count: 3,
      shift_percent: 5,
      matched: [
        {
          label: 'AE1',
          baseline_hz: [500, 1600, 2300],
          current_hz: [505, 1616, 2323],
          variation_log: 0.02,
          shift_percent: null,
        },
      ],
    },
  });
  assert.match(nodes[1]!.textContent!, /\+5\.0%/);
  const table = nodes.at(-1)!;
  assert.match(table.textContent!, /AE1 \/æ\/ .*cat.*Within baseline variation/);
  assert.match(table.textContent!, /500 · 1600 · 2300/);
  assert.match(table.textContent!, /505 · 1616 · 2323/);
});
