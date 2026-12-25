// Compare shows a change between two takes only when both were read the same way, and judges
// it against the voiced time each take saved.
import assert from 'node:assert/strict';
import test from 'node:test';
import {
  compareResonanceScale,
  headlineValue,
  methodChanged,
} from '../../web/app/studio/compare-logic';

const setup = { sample_rate: 16000, setup_fingerprint: 'a'.repeat(32) };

function take(scale: number, version: string | null, voicedSeconds?: number) {
  return {
    audio_info: setup,
    headlines: { resonance_scale: scale },
    method_versions: version == null ? {} : { resonance_scale: version },
    resonance_scale_voiced_s: voicedSeconds,
  } as never;
}

test('takes read by different resonance methods show no percent change', () => {
  const result = compareResonanceScale(take(1, '1', 30), take(1.1, '2', 30));
  assert.equal(result?.changed, true);
  assert.equal(result?.deltaPct, null);
  assert.equal(result?.steady, false);
  assert.equal(result?.mdc95Pct, null);
});

test('a take saved before versions were recorded counts as another method', () => {
  assert.equal(methodChanged(take(1, null), take(1.1, '2'), 'resonance_scale'), true);
  assert.equal(methodChanged(take(1.1, '2'), take(1, null), 'resonance_scale'), true);
  assert.equal(compareResonanceScale(take(1, null, 30), take(1.1, '2', 30))?.deltaPct, null);
});

test('the voiced time saved with a recording sets how large a change must be', () => {
  // 100 × ln(1.04) = 3.92: over the 3.21 floor at 32.31 s, under the 6.12 floor at 7.78 s.
  const long = compareResonanceScale(take(1, '2', 32.31), take(1.04, '2', 32.31));
  assert.ok(Math.abs((long?.mdc95Pct ?? 0) - 3.21) < 1e-6);
  assert.equal(long?.steady, false);
  const short = compareResonanceScale(take(1, '2', 7.78), take(1.04, '2', 32.31));
  assert.ok(Math.abs((short?.mdc95Pct ?? 0) - 6.12) < 1e-6);
  assert.equal(short?.steady, true);
});

test('a headline that was withheld is missing, not zero', () => {
  const withheld = { headlines: { f0: null } } as never;
  assert.equal(headlineValue(withheld, 'f0'), null);
});
