import assert from 'node:assert/strict';
import test from 'node:test';
import { chooseSetting } from '../web_golden/practice-take-settings.mjs';
import { boot, drain, storedTake } from './practice-registry-fixture.mjs';
import { library } from './practice-pitch-target-fixture.mjs';

async function contrast(t, phone) {
  const c = await boot(t);
  c.phone.matches = phone;
  c.bodies.exercises = library(180, 'history');
  c.M.application.patchPreferences = async (patch) => Object.assign(c.bodies.preferences, patch);
  await c.activate();
  await c.chooseMetric('Both');
  assert.equal(c.hooks.ui.gaugesRow.children.length, 2);
  await c.pick('resonance-contrast');
  c.clock.capture = 0;
  c.sound = async (pitch, resonance, count = 1, reasons = []) => {
    for (let i = 0; i < count; i++) {
      c.clients.at(-1).cb.onPacket({
        frame: {
          timestamp_s: c.clock.capture,
          duration_s: 0.02,
          voiced: pitch != null,
          f0_hz: pitch,
          reasons,
          rms_dbfs: -18,
        },
        resonance: { formant_dispersion_hz: resonance },
      });
      c.clock.capture += 0.02;
    }
    await drain();
  };
  return c;
}

for (const phone of [true, false]) {
  test(
    'one resonance gauge and a binary pitch warning on ' + (phone ? 'phone' : 'desktop'),
    async (t) => {
      const c = await contrast(t, phone);
      const { ui, state } = c.hooks;
      await c.start();
      assert.equal(ui.gaugesRow.children.length, 1);
      assert.equal(ui.gaugesRow.firstChild.dataset.metric, 'resonance');
      assert.equal(ui.takeSettings.mark.hidden, true);
      assert.equal(ui.contourStrip.style.display, 'none');
      assert.match(ui.contrast.root.textContent, /A · Darker/);
      assert.equal(ui.gaugeZone.querySelectorAll('.va-guardrail').length, 1);
      await c.sound(155, 980, 8);
      assert.equal(ui.guardrail.hidden, true, 'onset and brief excursions stay quiet');
      await c.sound(155, 980);
      assert.equal(ui.guardrail.hidden, false);
      assert.equal(ui.guardrail.textContent, 'Pitch outside your band');
      state.target = { low: 80, high: 120 };
      await c.sound(165, 980);
      assert.equal(ui.guardrail.hidden, true, 'use the frozen band and include its edges');
      await c.sound(260, 980, 8);
      assert.equal(ui.guardrail.hidden, false);
      await c.sound(260, 980, 1, ['pitch_ambiguous']);
      assert.equal(ui.guardrail.hidden, true);
      await c.sound(260, 980, 8);
      await c.sound(null, null);
      assert.equal(ui.guardrail.hidden, true);
      await c.stop('contrast');
      await c.discard();
      await c.pick('');
      assert.equal(ui.gaugesRow.children.length, 2);
    }
  );
}

test('Blind keeps both parts behind the rating write and starts the next take at A', async (t) => {
  const c = await contrast(t, false);
  const { ui, state } = c.hooks;
  await chooseSetting(c.window, 'Feedback', 'Blind', c.click);
  await c.start();
  assert.equal(ui.main.dataset.fb, 'blind');
  await c.sound(140, 920, 20);
  assert.doesNotMatch(ui.gaugesRow.textContent, /920/);
  assert.equal(ui.guardrail.hidden, true);
  await c.click(ui.contrast.next);
  assert.match(ui.contrast.root.textContent, /B · Brighter/);
  // The first 300 ms of B still include A in the trailing resonance window.
  await c.sound(146, 920, 15);
  await c.sound(150, 1150, 1);
  await c.stop('blind');
  assert.ok(ui.recapPanel.querySelector('[aria-label="Play the take"]'));
  assert.equal(ui.numbersBlock.isConnected, false);
  assert.doesNotMatch(ui.recapPanel.textContent, /Hz|%/);
  await c.click(ui.ratingRadios[3]);
  assert.equal((await storedTake(c.window, state.take.record_id)).practice.self_rating, 4);
  assert.ok(ui.numbersBlock.isConnected);
  assert.match(ui.numbersBlock.textContent, /Resonance \(F1–F3\)/);
  assert.match(
    ui.summaryStats.textContent,
    /A · Darker920 HzPitch 140 HzB · Brighter1150 HzPitch 146 Hz/
  );
  await c.click(ui.ratingRadios[0]);
  await c.click(ui.saveBtn);
  assert.equal(c.creates[0].self_rating, 4);
  assert.deepEqual(
    c.creates[0].context.feedback.intervals.map((i) => i.segment_id),
    ['darker', 'brighter']
  );
  assert.equal(c.creates[0].exercise_adherence, null);
  assert.equal(c.creates[0].percent_in_target, null);
  await c.start();
  assert.match(ui.contrast.root.textContent, /A · Darker/);
  await c.sound(190, 1000, 20);
  await c.stop('partial');
  await c.click(ui.skipRatingBtn);
  await c.click(ui.ratingRadios[1]);
  assert.equal(state.selfRating, null);
  assert.match(ui.summaryStats.textContent, /B · Brighter—Pitch unavailable/);
  await c.discard();
});
