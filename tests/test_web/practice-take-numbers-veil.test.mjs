// The rating records what the learner heard before any number (#949): while a recap's rating is
// open, the side panel's numbers from the take and the pitch trace are hidden from sight and
// from assistive technology, as the recap's own numbers are, and show with them.
import assert from 'node:assert/strict';
import test from 'node:test';
import { drain, boot } from './practice-registry-fixture.mjs';

// Each side-panel readout of the take: hidden when it sits in a blurred, inert subtree.
const readouts = c => {
  const ui = c.hooks.ui;
  return { 'pitch in band': ui.inTargetPctText, 'time in band': ui.timeInTargetText, voiced: ui.voicedText, duration: ui.durationText, trace: ui.trace };
};
const hidden = c => Object.fromEntries(Object.entries(readouts(c)).map(([name, node]) =>
  [name, !!node.closest('[inert]') && !!node.closest('.blurred')]));
const all = value => ({ 'pitch in band': value, 'time in band': value, voiced: value, duration: value, trace: value });

async function takeInBand(c) {
  c.hooks.state.target = { low: 150, high: 250 };
  await c.start();
  for (let i = 0; i < 10; i++) c.clients.at(-1).cb.onPacket({ frame: { timestamp_s: i * 0.02, voiced: true, f0_hz: 190, duration_s: 0.02, rms_dbfs: -20 } });
  await drain();
  await c.stop('held-1');
}

for (const action of ['showResultsBtn', 'skipRatingBtn', 'saveBtn']) test(`after Stop the side panel's numbers and trace are hidden until ${action} shows the numbers`, async t => {
  const c = await boot(t); await c.activate();
  await takeInBand(c);
  assert.equal(c.hooks.ui.inTargetPctText.textContent, '100%');
  assert.deepEqual(hidden(c), all(true));
  await c.click(c.hooks.ui.ratingDots[3]);
  await c.click(c.hooks.ui[action]);
  assert.deepEqual(hidden(c), all(false));
});

test('a fresh recap hides the side panel again, and Discard leaves it readable for the next take', async t => {
  const c = await boot(t); await c.activate();
  await takeInBand(c);
  await c.click(c.hooks.ui.skipRatingBtn);
  await c.click(c.hooks.ui.saveBtn);
  await c.start();
  assert.deepEqual(hidden(c), all(false));
  await c.stop('held-2');
  assert.deepEqual(hidden(c), all(true));
  await c.click(c.hooks.ui.discardBtn);
  assert.deepEqual(hidden(c), all(false));
});
