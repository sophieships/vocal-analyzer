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

type Clip = Parameters<typeof compareVowels>[0];

// The pitch mask already excludes ambiguous frames and gates voicing. Trim
// only the edges so pauses and missing matches retain their original offsets.
function voicedSpan(clip: Clip) {
  const start = clip.findIndex((f) => f.pitch != null);
  if (start < 0) return { start: 0, frames: [] };
  let end = clip.length;
  while (clip[end - 1].pitch == null) end--;
  return { start, frames: clip.slice(start, end) };
}

function timingChecks(first: Clip, second: Clip) {
  const delayed = [...Array.from({ length: 5 }, () => ({ pitch: null, match: null })), ...second];
  const a = voicedSpan(first).frames;
  const { start, frames: b } = voicedSpan(second);
  // Remove the final fifth of B's voiced span, leaving its initial silence intact.
  const shorter = second.slice(0, start + Math.round(b.length * 0.8));
  return {
    offset: compareVowels(first, delayed, 'paired'),
    onset: compareVowels(a, b, 'paired'),
    onset_offset: compareVowels(a, voicedSpan(delayed).frames, 'paired'),
    shorter: compareVowels(first, shorter, 'paired'),
    onset_shorter: compareVowels(a, voicedSpan(shorter).frames, 'paired'),
  };
}

function evaluate({ frames, trials, split }: Experiment) {
  const scores: Record<string, ReturnType<typeof compareVowels> | { reason: 'calibration' }> = {};
  for (const [name, { shared, results }] of Object.entries(trials)) {
    // The margin and timing changes apply only to extracted frames.
    const run = (key: string, minimumGap: number) => {
      if (results.length) assert.equal(frames.length, results.length);
      const matches = results.map(([match, gap]) =>
        gap != null && gap < minimumGap ? null : match
      );
      const aligned = results.length ? alignFrames(frames, matches, shared, 0.02) : [];
      const first = aligned.slice(0, split);
      const second = aligned.slice(split);
      const record = (suffix: string, result: ReturnType<typeof compareVowels>) => {
        scores[key + suffix] = results.length ? result : { reason: 'calibration' };
      };
      record('', compareVowels(first, second));
      record('_paired', compareVowels(first, second, 'paired'));
      if (!minimumGap)
        for (const [suffix, result] of Object.entries(timingChecks(first, second)))
          record('_' + suffix, result);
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
