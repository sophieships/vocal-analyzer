// Target-band cases for practice_flow.mjs: how a take scores its frames against
// the served pitch band. practice_flow.mjs runs them with its own cases;
// tests/test_web/test_practice_target_flow_js.py asserts on them.

import { defaultBootBodies } from './boot-fetch.mjs';
import {
  boot,
  closeWindow,
  gauges,
  guidedBodies,
  lastRecord,
  snapshot,
  voiced,
} from './practice_flow_fixture.mjs';

export const TARGET_CASES = {
  async live_pitch_uses_exercise_tolerance() {
    const results = [];
    for (const f0 of [56, 56.2, 55.99, 59.5, 60, 60.5, 80, 80.5]) {
      const bodies = guidedBodies();
      const exercise = bodies.exercises.items.find((item) => item.id === 'phrase-read');
      exercise.tolerance = 2;
      exercise.targets = [
        { time_s: 0, value: 62 },
        { time_s: 9, value: 78 },
      ];
      const ctx = await boot({ bodies });
      await ctx.pick('phrase-read');
      await ctx.startTake();
      await ctx.sing([f0, f0]);
      // The pill names a state once it has held 150 ms.
      ctx.clock.now += 200;
      ctx.hooks.renderLive();
      const [pitch] = gauges(ctx);
      results.push({ pill: pitch.pill, status: pitch.status, dwell: ctx.state.inTargetS });
      closeWindow(ctx.window);
    }
    return results;
  },

  async goal_dwell_uses_raw_band() {
    const results = [];
    for (const f0 of [145.5, 144.5, 145, 175]) {
      const sessions = defaultBootBodies().sessions;
      sessions.targets.pitch = { low: 145, high: 175 };
      const ctx = await boot({ bodies: { sessions } });
      await ctx.startTake();
      ctx.client.cb.onPacket(voiced(f0, { frame: { duration_s: 0.02 } }));
      await ctx.sing([f0, f0], { frame: { duration_s: 0.5 } });
      // The second of audio has also passed on the clock, which caps the time in the band.
      ctx.clock.now += 1000;
      ctx.hooks.renderLive();
      results.push({
        dwell: ctx.state.inTargetS,
        scored: ctx.state.pitchScoredS,
        inBand: snapshot(ctx).inBand,
      });
      closeWindow(ctx.window);
    }
    return results;
  },

  async tracking_only_profile() {
    const sessions = defaultBootBodies().sessions;
    sessions.targets = { pitch: null, resonance: null };
    const ctx = await boot({ bodies: { sessions } });
    const idle = snapshot(ctx);
    const gauge = gauges(ctx)[0];
    await ctx.takeToRecap();
    await ctx.click(ctx.ui.skipRatingBtn);
    const recap = snapshot(ctx);
    await ctx.click(ctx.ui.saveBtn);
    const record = lastRecord(ctx);
    return {
      idle,
      gauge,
      recap,
      record: {
        target_low: record.target_low,
        target_high: record.target_high,
        percent_in_target: record.percent_in_target,
        median_pitch_hz: record.median_pitch_hz,
      },
    };
  },
};
