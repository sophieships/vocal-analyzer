import assert from 'node:assert/strict';
import test from 'node:test';
import { boot } from './practice-registry-fixture.mjs';
import { setHash } from '../web_golden/studio_app_harness.mjs';

test('only the revealed Blind recap and the Pitch view show agreement with saved ratings', async (t) => {
  const c = await boot(t);
  c.M.application.listPracticeRecords = async () => ({
    items: [4, 3, 2, 1].map((rating) => ({
      timestamp: new Date(Date.UTC(2025, 0, rating)).toISOString(),
      id: 'take-' + rating,
      self_rating: rating,
      feedback_mode: 'blind',
      median_pitch_hz: 140 + rating * 10,
      percent_in_target: rating * 20,
      target_low: 165,
      target_high: 255,
      duration_seconds: 10,
    })),
  });
  await c.activate();
  await c.pick('carryover-prompt');
  const { ui } = c.hooks;
  const summary = /In 3 of your last 3 Blind comparisons/;
  await c.start();
  c.voice();
  assert.doesNotMatch(ui.main.textContent, summary);
  await c.stop('carryover');
  assert.doesNotMatch(ui.recapPanel.textContent, summary);
  await c.click(ui.ratingRadios[2]);
  assert.match(ui.ratingBlock.textContent, summary);
  await c.discard();
  await setHash(c.window, 'progress');
  const progress = c.window.document.querySelector('#progress-view');
  assert.match(progress.textContent, summary);
  const buttons = [...progress.querySelectorAll('button')];
  await c.click(buttons.find((b) => b.textContent === 'Resonance'));
  assert.doesNotMatch(progress.textContent, summary);
});
