// Voicing-gate cases for practice_flow.mjs: a take's isolated voiced frames are onsets the gate
// refuses, so a take of only those heard no voice, and the gate re-arms for each take. practice_flow.mjs runs them with its own cases;
// tests/test_web/test_practice_flow_js.py asserts on them.

import { boot, drain, silent, snapshot, voiced } from "./practice_flow_fixture.mjs";
import { notices } from "./practice_notices.mjs";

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
    return { recap: snapshot(ctx), notices: notices(ctx), deleted: ctx.callsOf("deleteSession") };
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
    return { recap: snapshot(ctx), notices: notices(ctx), deleted: ctx.callsOf("deleteSession") };
  },
};
