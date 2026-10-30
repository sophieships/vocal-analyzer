// Running-view cases for practice_flow.mjs (#1084 P4): the rate the live number changes at and peek
// in Glance by Space and by a press and hold.
// tests/test_web/test_practice_running_js.py asserts on them.

import { boot, drain, text, voiced } from "./practice_flow_fixture.mjs";

const pitchValue = (ctx) => text(ctx.state.gauges[0].root.querySelector(".lg-value"));

function key(ctx, type, target = ctx.window.document.body) {
  const event = new ctx.window.KeyboardEvent(type, { key: " ", bubbles: true, cancelable: true });
  target.dispatchEvent(event);
  return event.defaultPrevented;
}

function pointer(ctx, type, target) {
  target.dispatchEvent(new ctx.window.MouseEvent(type, { button: 0, bubbles: true, cancelable: true }));
}

const peeking = (ctx) => ctx.ui.main.hasAttribute("data-peek");

export const RUNNING_CASES = {
  async readout_number_changes_at_a_readable_rate() {
    const ctx = await boot();
    await ctx.startTake();
    const seen = [];
    // [ms after the first frame, the frame's pitch in Hz]. The voicing gate drops the first voiced
    // frame, so the take opens with two.
    const frames = [[0, 200], [0, 200], [100, 230], [160, 230], [220, 231], [400, 231], [450, 231], [700, 241]];
    const startMs = ctx.clock.now;
    for (const [atMs, f0] of frames) {
      ctx.clock.now = startMs + atMs;
      ctx.client.cb.onPacket(voiced(f0));
      await drain();
      seen.push([atMs, pitchValue(ctx)]);
    }
    return { seen };
  },

  async space_peeks_in_glance_while_a_take_runs() {
    const ctx = await boot();
    await ctx.click(ctx.ui.feedbackButtons.glance);
    await ctx.startTake();
    const peekText = text(ctx.ui.peekButton);
    const held = key(ctx, "keydown");
    const duringHold = peeking(ctx);
    // A held key repeats; the peek holds and nothing restarts.
    const repeat = new ctx.window.KeyboardEvent("keydown", { key: " ", repeat: true, bubbles: true, cancelable: true });
    ctx.window.document.body.dispatchEvent(repeat);
    await drain();
    key(ctx, "keyup");
    const afterRelease = peeking(ctx);
    // Space on the focused peek button peeks too.
    const onButton = key(ctx, "keydown", ctx.ui.peekButton);
    const buttonPeek = peeking(ctx);
    key(ctx, "keyup", ctx.ui.peekButton);
    await drain();
    return {
      peekText, held, duringHold, afterRelease, onButton, buttonPeek,
      starts: ctx.client.starts.length, stops: ctx.client.stops,
      circle: text(ctx.ui.transportBtn), running: ctx.state.running,
    };
  },

  async space_in_guide_while_running_neither_stops_nor_restarts() {
    const ctx = await boot();
    await ctx.startTake();
    const prevented = key(ctx, "keydown");
    key(ctx, "keyup");
    await drain();
    return { prevented, starts: ctx.client.starts.length, stops: ctx.client.stops, circle: text(ctx.ui.transportBtn) };
  },

  async press_and_hold_peeks_in_glance() {
    const ctx = await boot();
    await ctx.click(ctx.ui.feedbackButtons.glance);
    await ctx.startTake();
    pointer(ctx, "pointerdown", ctx.ui.peekButton);
    const onButton = peeking(ctx);
    pointer(ctx, "pointerup", ctx.ui.peekButton);
    const released = peeking(ctx);
    const plot = ctx.state.gauges[0].root.querySelector(".lg-plot");
    pointer(ctx, "pointerdown", plot);
    const onGauge = peeking(ctx);
    pointer(ctx, "pointercancel", plot);
    const cancelled = peeking(ctx);
    return { onButton, released, onGauge, cancelled };
  },
};
