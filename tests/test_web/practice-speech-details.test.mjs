import assert from 'node:assert/strict';
import test from 'node:test';
import { boot, drain } from './practice-registry-fixture.mjs';
import { speechDetails } from '../../web/app/speech-details.ts';

const sibilants = { center_of_gravity_hz: 6530, total_duration_s: 0.24 };
const unvoiced = { voiced: false, duration_s: 0.02, rms_dbfs: -22 };

function fricative(c, rms_dbfs = -22, frames = 12) {
  for (let i = 1; i <= frames; i++)
    c.clients.at(-1).cb.onPacket({
      frame: { ...unvoiced, rms_dbfs },
      sibilants: { ...sibilants, total_duration_s: i * 0.02 },
    });
}

// The fixture's regular stop supplies voiced frames if none were sent.
async function stopUnvoiced(c) {
  c.clock.now += 3000;
  await c.click(c.hooks.ui.transportBtn);
  c.clients.at(-1).cb.onStopped('sibilants');
  await drain();
}

test('unvoiced sibilants alone open the recap without manufacturing a pitch outcome', async (t) => {
  const c = await boot(t);
  await c.activate();
  await c.start();
  const { ui, state } = c.hooks;
  fricative(c);
  c.clients.at(-1).cb.onPacket({ frame: unvoiced, sibilants: { center_of_gravity_hz: null } });
  await stopUnvoiced(c);
  assert.equal(state.lastSummary.summary.percentInTarget, null);
  assert.equal(ui.takeQualityNote.hidden, true);
  assert.doesNotMatch(ui.recapPanel.textContent, /6530/);
  await c.click(ui.skipRatingBtn);
  assert.match(ui.numbersBlock.textContent, /sibilant brightness .*6530 Hz across 0.24 s/);
  assert.doesNotMatch(ui.numbersBlock.textContent, /Time in your band|Pitch range/);
});

for (const [sound, level, frames] of [
  ['whine', -75, 100],
  ['hiss', -80, 100],
  ['short burst', -22, 4],
]) {
  test(sound + ' without voiced frames cannot open a savable recap', async (t) => {
    const c = await boot(t);
    await c.activate();
    await c.start();
    fricative(c, level, frames);
    await stopUnvoiced(c);
    assert.match(c.window.document.body.textContent, /No voice was heard/);
    assert.equal(c.hooks.state.lastSummary, null);
    assert.equal(c.hooks.ui.recapPanel.style.display, 'none');
    assert.deepEqual(c.deletes, ['sibilants']);
    assert.deepEqual(c.creates, []);
  });
}

test('a sibilant does not hide the silence warning for a mostly silent voiced take', async (t) => {
  const c = await boot(t);
  await c.activate();
  await c.start();
  for (let i = 0; i < 21; i++)
    c.clients.at(-1).cb.onPacket({ frame: { ...unvoiced, voiced: true, f0_hz: 180 } });
  fricative(c);
  c.clock.now += 25000;
  await c.stop('speech');
  const { takeQualityNote } = c.hooks.ui;
  assert.equal(takeQualityNote.hidden, false);
  assert.equal(takeQualityNote.textContent, 'Most of this take was silence.');
});

test('two seconds of silence preserve whole-take pitch and the best supported sibilants', async (t) => {
  const c = await boot(t);
  await c.activate();
  await c.start();
  const { ui } = c.hooks;
  const { cb } = c.clients.at(-1);
  for (let i = -1; i <= 100; i++)
    cb.onPacket({ frame: { ...unvoiced, voiced: true, f0_hz: i < 0 ? 500 : 150 + i } });
  fricative(c);
  for (let i = 0; i < 100; i++)
    cb.onPacket({
      frame: { ...unvoiced, rms_dbfs: -100 },
      rolling: { iqr_f0_hz: 0, p5_f0_hz: 250, p95_f0_hz: 250 },
      sibilants: i < 95 ? { center_of_gravity_hz: 5900, total_duration_s: 0.04 } : null,
    });
  await c.stop('speech');
  assert.doesNotMatch(ui.recapPanel.textContent, /6530|50.0 Hz/);
  await c.click(ui.ratingRadios[1]);
  assert.match(ui.numbersBlock.textContent, /155–245 Hz.*50\.0 Hz.*6530 Hz across 0\.24 s/);
  await c.discard();
  await c.start();
  await c.stop('second');
  await c.click(ui.skipRatingBtn);
  assert.doesNotMatch(ui.numbersBlock.textContent, /6530|50\.0 Hz/);
  assert.equal(speechDetails(NaN, 0, 0), '');
  assert.match(speechDetails(0), /0.0 Hz/);
});
