import assert from 'node:assert/strict';
import test from 'node:test';
import { chooseSetting } from '../web_golden/practice-take-settings.mjs';
import { boot, drain, storedTake } from './practice-registry-fixture.mjs';
import { library } from './practice-pitch-target-fixture.mjs';

async function contrast(t, phone, pitchDelayS = 0) {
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
        timestamp_s: c.clock.capture,
        input: { duration_s: 0.02, clipping_fraction: 0 },
        frame: {
          timestamp_s: Math.max(0, c.clock.capture - pitchDelayS),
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

test('B checks the note from A even when both notes fit the pitch band', async (t) => {
  const c = await contrast(t, false);
  const { ui } = c.hooks;
  await c.start();
  await c.sound(180, 940, 20);
  await c.click(ui.contrast.next);
  await c.sound(210, 1000, 7);
  assert.equal(ui.guardrail.hidden, true);
  await c.sound(210, 1000);
  assert.equal(ui.guardrail.hidden, false);
  assert.equal(ui.guardrail.textContent, 'Match the note from A');
  await c.sound(180, 1000);
  assert.equal(ui.guardrail.hidden, true);
  await c.sound(210, 1000, 16);
  await c.stop('two-notes');
  assert.ok(ui.recapPanel.querySelector('[aria-label="Play the take"]'));
  assert.doesNotMatch(ui.recapPanel.textContent, /Repeat both sounds/);
  await c.click(ui.skipRatingBtn);
  assert.match(ui.recapPanel.textContent, /Repeat both sounds on the same note/);
  await c.discard();
});

test('one semitone in either direction counts as the same note in the drill and recap', async (t) => {
  const c = await contrast(t, false);
  const { ui, state } = c.hooks;
  state.resonanceUnit = 'vtl_cm';
  for (const [a, b, outside] of [
    [125, 132.43288679491192, 132.44],
    [132.43288679491192, 125, 124.99],
  ]) {
    await c.start();
    await c.sound(a, 1000, 16);
    await c.click(ui.contrast.next);
    await c.sound(outside, 1100, 8);
    assert.equal(ui.guardrail.hidden, false);
    await c.sound(b, 1100, 15);
    assert.equal(ui.guardrail.hidden, true);
    await c.stop('semitone-' + a);
    await c.click(ui.skipRatingBtn);
    assert.doesNotMatch(ui.recapPanel.textContent, /Hold each|Repeat both sounds/);
    assert.match(ui.summaryStats.textContent, /A · Darker17\.5 cm.*B · Brighter15\.9 cm/);
    await c.discard();
  }
});

test('a missing B asks for a longer hold even when A has no steady note', async (t) => {
  const c = await contrast(t, false);
  const { ui } = c.hooks;
  await c.start();
  await c.sound(140, 1000, 11);
  await c.sound(200, 1000, 10);
  await c.stop('unsteady');
  await c.click(ui.skipRatingBtn);
  assert.match(ui.recapPanel.textContent, /Hold each “ah” a little longer/);
  await c.discard();
});

test('a late A packet can complete the reference without carrying its warning into B', async (t) => {
  const c = await contrast(t, true);
  const { ui } = c.hooks;
  await c.start();
  await c.sound(140, null, 12);
  assert.equal(ui.guardrail.hidden, false);
  c.clock.capture += 0.1;
  await c.click(ui.contrast.next);
  assert.equal(ui.guardrail.hidden, true);
  c.clock.capture -= 0.1;
  await c.sound(140, null, 4);
  await c.sound(140, 940);
  assert.equal(ui.guardrail.hidden, true);
  await c.sound(140, 1000, 20);
  assert.equal(ui.guardrail.hidden, true, 'B can match A outside the profile band');
  await c.sound(180, 1000, 8);
  assert.equal(ui.guardrail.hidden, false);
  await c.stop('delayed');
  await c.click(ui.skipRatingBtn);
  assert.match(ui.summaryStats.textContent, /A · Darker940 HzPitch 140 Hz/);
  assert.doesNotMatch(ui.recapPanel.textContent, /Hold each|Repeat both sounds/);
  await c.discard();
});

test('delayed A pitch counts while resonance spanning the switch belongs to neither part', async (t) => {
  const c = await contrast(t, false, 0.105);
  const { ui } = c.hooks;
  await c.start();
  await c.sound(null, null, 7);
  await c.sound(180, null, 12);
  // The switch occurs halfway through the next capture hop.
  c.clock.capture += 0.01;
  await c.click(ui.contrast.next);
  c.clock.capture -= 0.01;
  await c.sound(180, 750, 16);
  await c.sound(250, 1120, 1, ['pitch_ambiguous']);
  await c.sound(180, null, 5);
  await c.stop('separate-clocks');
  await c.click(ui.skipRatingBtn);
  assert.match(
    ui.summaryStats.textContent,
    /A · Darker—Pitch 180 HzB · Brighter1120 HzPitch 180 Hz/
  );
  assert.doesNotMatch(ui.recapPanel.textContent, /Hold each|Repeat both sounds/);
  await c.discard();
});

test('Tracking only needs a clear A before B can show a pitch warning', async (t) => {
  const c = await contrast(t, false);
  const { ui, state } = c.hooks;
  state.target = null;
  for (const frames of [10, 20]) {
    await c.start();
    await c.sound(140, 940, frames);
    assert.equal(ui.guardrail.hidden, true);
    await c.click(ui.contrast.next);
    await c.sound(180, 1000, 20);
    assert.equal(ui.guardrail.hidden, frames === 10);
    await c.stop('tracking-' + frames);
    await c.discard();
  }
});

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
  // After 320 ms in B, the oldest 30 ms LPC frame can still include A.
  await c.sound(170, 920, 16);
  await c.sound(175, 1150, 1);
  assert.equal(ui.guardrail.hidden, true);
  await c.stop('blind');
  assert.ok(ui.recapPanel.querySelector('[aria-label="Play the take"]'));
  assert.equal(ui.numbersBlock.isConnected, false);
  assert.doesNotMatch(ui.recapPanel.textContent, /Hz|%|Repeat both sounds/);
  await c.click(ui.ratingRadios[3]);
  assert.equal((await storedTake(c.window, state.take.record_id)).practice.self_rating, 4);
  assert.ok(ui.numbersBlock.isConnected);
  assert.match(ui.numbersBlock.textContent, /Resonance \(F1–F3\)/);
  assert.match(
    ui.summaryStats.textContent,
    /A · Darker920 HzPitch 140 HzB · Brighter1150 HzPitch 170 Hz/
  );
  assert.match(ui.recapPanel.textContent, /Repeat both sounds on the same note/);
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
  assert.match(ui.recapPanel.textContent, /Hold each “ah” a little longer/);
  await c.discard();
});
