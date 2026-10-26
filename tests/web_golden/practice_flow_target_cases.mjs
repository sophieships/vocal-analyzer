// Target-band cases for practice_flow.mjs: how a take scores its frames against
// the served pitch band. practice_flow.mjs runs them with its own cases;
// tests/test_web/test_practice_target_flow_js.py asserts on them.

import { defaultBootBodies } from "./boot-fetch.mjs";
import { boot, closeWindow, gauges, lastRecord, snapshot, voiced } from "./practice_flow_fixture.mjs";

export const TARGET_CASES = {
  async goal_dwell_uses_raw_band() {
    const results = [];
    for (const f0 of [145.5, 144.5, 145, 175]) {
      const sessions = defaultBootBodies().sessions;
      sessions.targets.pitch = { low: 145, high: 175 };
      const ctx = await boot({ bodies: { sessions } });
      await ctx.startTake();
      ctx.client.cb.onPacket(voiced(f0, { frame: { duration_s: 0.02 } }));
      await ctx.sing([f0, f0], { frame: { duration_s: 0.5 } });
      results.push({ dwell: ctx.state.inTargetS, scored: ctx.state.pitchScoredS, cells: snapshot(ctx).cells });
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
    const recap = snapshot(ctx);
    await ctx.click(ctx.ui.saveBtn);
    const record = lastRecord(ctx);
    return {
      idle, gauge, recap,
      record: { target_low: record.target_low, target_high: record.target_high,
        percent_in_target: record.percent_in_target, median_pitch_hz: record.median_pitch_hz },
    };
  },
};
