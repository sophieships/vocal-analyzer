import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import test from 'node:test';

function hold(start: number, count: number, shift: number) {
  // The gate accepts pitch on the second consecutive voiced frame.
  return Array.from({ length: 40 }, (_, i) => (i >= start - 1 && i < start + count ? shift : null));
}

function replay(first: (number | null)[], second: (number | null)[]) {
  const values = [...first, ...second];
  const frames = values.map((value, i) => ({
    timestamp_s: (i + 1) * 0.02 - 0.025,
    voiced: value != null,
    f0_hz: value == null ? null : 180,
  }));
  const results = values.map((shift_pct) => [{ confidence: 'high', shift_pct }, null]);
  const trials = { trial: { shared: true, results }, failed: { shared: true, results: [] } };
  const input = JSON.stringify({ frames, trials, split: first.length });
  return JSON.parse(
    execFileSync(process.execPath, ['--import', 'tsx', 'benchmarks/contrast-ablation.ts'], {
      input,
      encoding: 'utf8',
    })
  );
}

test('pitch onset aligns unequal starts without counting silence toward the shorter hold', () => {
  const result = replay(hold(4, 20, 0), hold(12, 20, 5));
  assert.equal(result.trial_paired.reason, 'support');
  assert.equal(result.trial_offset.reason, 'support');
  assert.equal(result.trial_onset.shiftPct, 5);
  assert.equal(result.trial_onset_offset.shiftPct, 5);
  assert.equal(result.trial_shorter.reason, 'support');
  assert.equal(result.trial_onset_shorter.shiftPct, 5);
  assert.equal(result.failed_onset.reason, 'calibration');

  const reversed = replay(hold(12, 20, 5), hold(4, 18, 0));
  assert.equal(reversed.trial_onset.shiftPct.toFixed(2), '-4.76');
  assert.equal(reversed.trial_onset_shorter.reason, 'short');
});
