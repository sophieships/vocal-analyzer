// Voicing-gate cases for practice_flow.mjs: a take's isolated voiced frames are onsets the gate
// refuses, and the gate re-arms for each take. practice_flow.mjs runs them with its own cases;
// tests/test_web/test_practice_flow_js.py asserts on them.

import { boot, drain, recapNumbers, silent, snapshot, voiced } from "./practice_flow_fixture.mjs";

export const VOICING_CASES = {
  async onset_frame_is_gated_from_the_take() {
    const ctx = await boot();
    await ctx.startTake();
    // Alternating single voiced frames: each is an onset the gate refuses.
    ctx.client.cb.onPacket(silent());
    ctx.client.cb.onPacket(voiced(200));
    ctx.client.cb.onPacket(silent());
    ctx.client.cb.onPacket(voiced(200));
    ctx.client.cb.onPacket(silent());
    await drain();
    ctx.clock.now += 5_000;
    await ctx.click(ctx.ui.transportBtn);
    ctx.client.cb.onStopped("job-1");
    await drain();
    await ctx.click(ctx.ui.skipRatingBtn);
    return {
      recap: snapshot(ctx),
      stats: recapNumbers(ctx.ui),
    };
  },

  async voicing_gate_rearms_for_each_take() {
    const ctx = await boot();
    await ctx.takeToRecap({ f0s: [200, 200, 200, 200, 200] }); // ends voiced
    await ctx.click(ctx.ui.discardBtn);
    await ctx.startTake();
    ctx.client.cb.onPacket(voiced(200)); // the new take's first voiced frame
    ctx.client.cb.onPacket(silent());
    await drain();
    ctx.clock.now += 5_000;
    await ctx.click(ctx.ui.transportBtn);
    ctx.client.cb.onStopped("job-2");
    await drain();
    await ctx.click(ctx.ui.skipRatingBtn);
    return { recap: snapshot(ctx) };
  },
};
