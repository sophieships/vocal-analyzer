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
  const summary = /In 3 of the last 3 pairs of Blind takes/;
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

test('the latest setup or pitch method break restarts retention and carryover trends', async (t) => {
  const c = await boot(t);
  c.clock.now = new Date(2026, 0, 1).getTime();
  const timestamp = (day) => new Date(2025, 0, day, 12).toISOString();
  c.M.application.listPracticeRecords = async () => ({
    items: [1, 2, 3, 4, 5, 6].map((day) => ({
      id: String(day),
      timestamp: timestamp(day),
      feedback_mode: day === 1 ? 'guide' : 'blind',
      exercise_id: day === 1 ? null : 'carryover-prompt',
      median_pitch_hz: 180,
      exercise_adherence: day * 10,
    })),
  });
  const sessions = [1, 3, 5].map((day) => ({
    id: String(day),
    timestamp: timestamp(day),
    headlines: { f0: 180 },
    audio_info: { sample_rate: 48000, setup_fingerprint: (day === 1 ? 'a' : 'b').repeat(32) },
    method_versions: { f0: day === 5 ? '2' : '1' },
  }));
  sessions[1].sibilant_cog_hz = 6260;
  sessions[2].pitch_iqr_hz = 25;
  c.M.application.listSessions = async () => ({ items: sessions.slice().reverse() });
  await setHash(c.window, 'progress');
  const view = c.window.document.querySelector('#progress-view');
  assert.doesNotMatch(view.textContent, /Blind retention/);
  assert.match(view.textContent, /spontaneous speech · 2 takes.*Too few/);
  assert.doesNotMatch(view.textContent, /6260 Hz/);
  assert.match(view.textContent, /25.0 Hz/);
  sessions[2].method_versions.f0 = '1';
  await c.M.progress.reload();
  assert.match(view.textContent, /spontaneous speech · 4 takes.*40%, 50%, 60%/);
  assert.doesNotMatch(view.textContent, /Blind retention/);
  assert.match(view.textContent, /6260 Hz/);
  assert.match(view.textContent, /25.0 Hz/);
  sessions[0].audio_info.setup_fingerprint = 'b'.repeat(32);
  await c.M.progress.reload();
  assert.match(view.textContent, /Blind retention on later days · 5 takes/);
  sessions[2].audio_info = null;
  await c.M.progress.reload();
  assert.match(view.textContent, /Blind retention on later days · 5 takes/);
  assert.match(view.textContent, /spontaneous speech · 5 takes.*40%, 50%, 60%/);
  assert.match(view.textContent, /can’t verify that the microphone stayed the same/);
  await c.click([...view.querySelectorAll('button')].find((b) => b.textContent === '30 days'));
  assert.doesNotMatch(view.textContent, /Blind retention|spontaneous speech/);
});

test('the 30-day range respects a change from an older setup or method', async (t) => {
  const c = await boot(t);
  c.clock.now = new Date(2026, 0, 1, 12).getTime();
  const timestamp = (day) => new Date(c.clock.now + day * 86400000).toISOString();
  c.M.application.listPracticeRecords = async () => ({
    items: Array.from({ length: 8 }, (_, i) => ({
      id: String(i),
      timestamp: timestamp(i - 25),
      feedback_mode: i ? 'blind' : 'guide',
      exercise_id: 'carryover-prompt',
      exercise_adherence: i * 10,
    })),
  });
  const sessions = [-20, -40].map((day) => ({
    id: String(day),
    timestamp: timestamp(day),
    headlines: { f0: 180 },
    audio_info: { sample_rate: 48000, setup_fingerprint: (day === -40 ? 'a' : 'b').repeat(32) },
    method_versions: { f0: '1' },
  }));
  c.M.application.listSessions = async () => ({ items: sessions });
  await setHash(c.window, 'progress');
  const view = c.window.document.querySelector('#progress-view');
  await c.click([...view.querySelectorAll('button')].find((b) => b.textContent === '30 days'));
  const check = () => {
    assert.doesNotMatch(view.textContent, /Blind retention/);
    assert.match(view.textContent, /spontaneous speech · 3 takes.*50%, 60%, 70%/);
  };
  check();
  sessions[0].audio_info = sessions[1].audio_info;
  sessions[0].method_versions.f0 = '2';
  await c.M.progress.reload();
  check();
});
