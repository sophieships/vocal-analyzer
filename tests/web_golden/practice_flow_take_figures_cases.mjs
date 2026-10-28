// Take-figures cases for practice_flow.mjs: the side panel's cells and pitch trace after a take,
// and a fresh start for the next one. practice_flow.mjs runs them with its own cases;
// tests/test_web/test_practice_flow_js.py asserts on them.

import { boot, snapshot } from "./practice_flow_fixture.mjs";

export const TAKE_FIGURES_CASES = {
  async new_take_starts_every_counter_fresh() {
    const ctx = await boot();
    await ctx.takeToRecap();
    // The take's cells and trace show once the rating gate opens (U1-03).
    await ctx.click(ctx.ui.skipRatingBtn);
    const recap = snapshot(ctx);
    const recapTrace = ctx.ui.trace.getAttribute("d");
    await ctx.click(ctx.ui.saveBtn);
    const afterSave = snapshot(ctx);
    await ctx.startTake();
    const newTake = snapshot(ctx);
    return { recap, recapTrace, afterSave, newTake, newTakeTrace: ctx.ui.trace.getAttribute("d") };
  },
};
