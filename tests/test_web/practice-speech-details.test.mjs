import assert from 'node:assert/strict';
import test from 'node:test';
import { boot, drain } from './practice-registry-fixture.mjs';
import { speechDetails } from '../../web/app/speech-details.ts';

const sibilants = { center_of_gravity_hz: 6530, total_duration_s: 0.24 };
const unvoiced = { voiced: false, duration_s: 0.02, rms_dbfs: -22 };

test('unvoiced sibilants alone open the recap without manufacturing a pitch outcome', async (t) => {
  const c = await boot(t);
  await c.activate();
  await c.start();
  const { ui, state } = c.hooks;
  const { cb } = c.clients.at(-1);
  cb.onPacket({ frame: unvoiced, sibilants });
  cb.onPacket({ frame: unvoiced, sibilants: { center_of_gravity_hz: null } });
  await c.click(ui.transportBtn);
  cb.onStopped('sibilants');
  await drain();
  assert.equal(state.lastSummary.summary.percentInTarget, null);
  assert.doesNotMatch(ui.recapPanel.textContent, /6530/);
  await c.click(ui.skipRatingBtn);
  assert.match(ui.numbersBlock.textContent, /sibilant brightness .*6530 Hz across 0.24 s/);
  assert.doesNotMatch(ui.numbersBlock.textContent, /Time in your band|Pitch range/);
});

test('rolling pitch and sibilants use their own last usable windows and reset per take', async (t) => {
  const c = await boot(t);
  await c.activate();
  await c.start();
  const { ui } = c.hooks;
  const { cb } = c.clients.at(-1);
  cb.onPacket({ frame: unvoiced, sibilants });
  cb.onPacket({
    frame: { ...unvoiced, voiced: true, f0_hz: 184 },
    rolling: { iqr_f0_hz: 21.5, p5_f0_hz: 154, p95_f0_hz: 205 },
  });
  await c.stop('speech');
  assert.doesNotMatch(ui.recapPanel.textContent, /6530|21.5 Hz/);
  await c.click(ui.ratingRadios[1]);
  assert.match(ui.numbersBlock.textContent, /154–205 Hz.*21.5 Hz.*6530 Hz/);
  await c.discard();
  await c.start();
  await c.stop('second');
  await c.click(ui.skipRatingBtn);
  assert.doesNotMatch(ui.numbersBlock.textContent, /6530|21.5 Hz/);
  assert.equal(speechDetails(NaN, 0, 0), '');
  assert.match(speechDetails(0), /0.0 Hz/);
});
