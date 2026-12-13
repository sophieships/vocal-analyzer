/** Score each native variant on exactly the same delayed live frames. */
import assert from 'node:assert/strict';
import { createInterface } from 'node:readline';
import type { Contracts } from '../web/app/application/contracts';
import type { SnapshotMatchReading } from '../web/app/application/vowel-snapshot';
import { alignFrames, compareVowels } from './contrast-vowels';

type Match = [SnapshotMatchReading | null, number | null];
type Experiment = {
  frames: Contracts['RealtimePacket']['frame'][];
  trials: Record<string, { shared: boolean; results: Match[] }>;
  split: number;
};

function evaluate({ frames, trials, split }: Experiment) {
  const scores: Record<string, ReturnType<typeof compareVowels> | { reason: 'calibration' }> = {};
  for (const [name, { shared, results }] of Object.entries(trials)) {
    // The margin and extra 100 ms between starts are sensitivity checks.
    // No decision in the app uses either test.
    const run = (key: string, minimumGap: number) => {
      if (!results.length) {
        scores[key] = scores[key + '_paired'] = { reason: 'calibration' };
        if (!minimumGap) scores[key + '_offset'] = { reason: 'calibration' };
        return;
      }
      assert.equal(frames.length, results.length);
      const matches = results.map(([match, gap]) =>
        gap != null && gap < minimumGap ? null : match
      );
      const aligned = alignFrames(frames, matches, shared, 0.02);
      const first = aligned.slice(0, split);
      const second = aligned.slice(split);
      scores[key] = compareVowels(first, second);
      scores[key + '_paired'] = compareVowels(first, second, 'paired');
      if (!minimumGap) {
        const delayed = Array.from({ length: 5 }, () => ({ pitch: null, match: null }));
        scores[key + '_offset'] = compareVowels(first, [...delayed, ...second], 'paired');
      }
    };
    run(name, 0);
    run(name + '_gap', 0.5);
  }
  return scores;
}

async function main() {
  for await (const line of createInterface({ input: process.stdin })) {
    process.stdout.write(JSON.stringify(evaluate(JSON.parse(line))) + '\n');
  }
}

void main();
