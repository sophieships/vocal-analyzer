// Take-figures cases for practice_flow.mjs: the transport's clock and time inside the band during
// a take, the gauge trace, and a fresh start for the next take. practice_flow.mjs runs them with
// its own cases; tests/test_web/test_practice_flow_js.py asserts on them.

import { boot, drain, silent, snapshot } from "./practice_flow_fixture.mjs";

const traceOf = (ctx) => ctx.state.gauges[0].root.querySelector(".lg-trace-line").getAttribute("d");

export const TAKE_FIGURES_CASES = {
  async new_take_starts_every_counter_fresh() {
    const ctx = await boot();
    await ctx.startTake();
    const beforeVoice = snapshot(ctx);
    // Three voiced 1 s frames at 200 Hz, inside the 165–255 Hz band: the onset gate drops the
    // first, so the clock starts at the second and two seconds land inside the band.
    await ctx.sing([200, 200, 200]);
    ctx.clock.now += 5000;
    ctx.hooks.renderLive();
    const running = snapshot(ctx);
    const runningTrace = traceOf(ctx);
    ctx.clock.now += 1000;
    await ctx.click(ctx.ui.transportBtn);
    ctx.client.cb.onStopped("job-1");
    await drain();
    await ctx.click(ctx.ui.skipRatingBtn);
    await ctx.click(ctx.ui.saveBtn);
    await ctx.startTake();
    const newTake = snapshot(ctx);
    return { beforeVoice, running, runningTrace, newTake, newTakeTrace: traceOf(ctx) };
  },

  // Only Guide counts the time inside the band; Glance and Blind show the clock alone, and their
  // states say what to do instead of a number.
  async time_in_band_shows_only_in_guide() {
    const results = {};
    for (const mode of ["guide", "glance", "blind"]) {
      const ctx = await boot();
      await ctx.click(ctx.ui.feedbackButtons[mode]);
      await ctx.startTake();
      await ctx.sing([200, 200, 200]);
      // The packets arrive together, so their two in-band seconds come before the clock moves.
      ctx.hooks.renderLive();
      const beforeTheClock = snapshot(ctx).inBand;
      ctx.clock.now += 3000;
      ctx.hooks.renderLive();
      const view = snapshot(ctx);
      results[mode] = {
        beforeTheClock,
        fb: ctx.ui.main.getAttribute("data-fb"),
        time: view.transportTime,
        inBand: view.inBand,
        dwell: ctx.state.inTargetS,
        chip: ctx.ui.feedbackChip.root.querySelector("button").getAttribute("aria-label"),
        caption: ctx.ui.glanceCaption.textContent,
        listenFor: ctx.ui.listenFor.textContent,
      };
    }
    return results;
  },

  // Silence after the voice keeps the clock running and holds the last number, dimmed.
  async silence_mid_take_dims_the_number_and_keeps_the_clock() {
    const ctx = await boot();
    await ctx.startTake();
    await ctx.sing([200, 200, 200]);
    const gauge = ctx.state.gauges[0];
    const voicedNumber = gauge.hz.textContent;
    // The pitch display holds a reading for 600 ms across a gap, then lets it go.
    ctx.clock.now += 2000;
    for (let i = 0; i < 3; i++) ctx.client.cb.onPacket(silent());
    ctx.hooks.renderLive();
    return {
      voicedNumber,
      silentNumber: gauge.hz.textContent,
      voiced: gauge.view.root.getAttribute("data-voiced"),
      pill: gauge.pill.textContent,
      time: snapshot(ctx).transportTime,
    };
  },
};
