// Running-view cases for practice_flow.mjs: the rate the live number changes at and peek
// in Glance by Space and by a press and hold; and the end of a take the finalization limit could
// cut in two, through the real realtime client.
// tests/test_web/test_practice_running_js.py asserts on them.

import { boot, deferred, drain, text, voiced } from './practice_flow_fixture.mjs';
import { liveBoot } from './practice_live_client.mjs';

const pitchValue = (ctx) => text(ctx.state.gauges[0].root.querySelector('.lg-value'));

function key(ctx, type, target = ctx.window.document.body) {
  const event = new ctx.window.KeyboardEvent(type, { key: ' ', bubbles: true, cancelable: true });
  target.dispatchEvent(event);
  return event.defaultPrevented;
}

function pointer(ctx, type, target) {
  target.dispatchEvent(
    new ctx.window.MouseEvent(type, { button: 0, bubbles: true, cancelable: true })
  );
}

const peeking = (ctx) => ctx.ui.main.hasAttribute('data-peek');

export const RUNNING_CASES = {
  async readout_number_changes_at_a_readable_rate() {
    const ctx = await boot();
    await ctx.startTake();
    const seen = [];
    // [ms after the first frame, the frame's pitch in Hz]. The voicing gate drops the first voiced
    // frame, so the take opens with two.
    const frames = [
      [0, 200],
      [0, 200],
      [100, 230],
      [160, 230],
      [220, 231],
      [400, 231],
      [450, 231],
      [700, 241],
    ];
    const startMs = ctx.clock.now;
    for (const [atMs, f0] of frames) {
      ctx.clock.now = startMs + atMs;
      ctx.client.cb.onPacket(voiced(f0));
      await drain();
      seen.push([atMs, pitchValue(ctx)]);
    }
    return { seen };
  },

  // Space starts a take from the page and Esc ends it, with focus on nothing at either press.
  async space_and_escape_from_the_page_keep_focus_on_the_take() {
    const ctx = await boot();
    const doc = ctx.window.document;
    const escape = () =>
      doc.activeElement.dispatchEvent(
        new ctx.window.KeyboardEvent('keydown', { key: 'Escape', bubbles: true })
      );
    doc.activeElement.blur();
    key(ctx, 'keydown');
    await drain();
    ctx.client.cb.onStarted({});
    await drain();
    const running = text(doc.activeElement);
    await ctx.sing([200, 200, 200, 200, 200]);
    ctx.clock.now += 30000;
    // A press on the page's background takes focus off the circle.
    doc.activeElement.blur();
    escape();
    ctx.client.cb.onStopped('job-1');
    await drain();
    const recap = text(doc.activeElement);
    // Space still held from a peek repeats on the button that took focus; it must not arm it.
    const held = new ctx.window.KeyboardEvent('keydown', {
      key: ' ',
      repeat: true,
      bubbles: true,
      cancelable: true,
    });
    doc.activeElement.dispatchEvent(held);
    return { running, recap, heldSpacePresses: !held.defaultPrevented };
  },

  async space_peeks_in_glance_while_a_take_runs() {
    const ctx = await boot();
    await ctx.click(ctx.ui.feedbackButtons.glance);
    await ctx.startTake();
    const peekText = text(ctx.ui.peekButton);
    const held = key(ctx, 'keydown');
    const duringHold = peeking(ctx);
    // A held key repeats; the peek holds and nothing restarts.
    const repeat = new ctx.window.KeyboardEvent('keydown', {
      key: ' ',
      repeat: true,
      bubbles: true,
      cancelable: true,
    });
    ctx.window.document.body.dispatchEvent(repeat);
    await drain();
    key(ctx, 'keyup');
    const afterRelease = peeking(ctx);
    // Space on the focused peek button peeks too.
    const onButton = key(ctx, 'keydown', ctx.ui.peekButton);
    const buttonPeek = peeking(ctx);
    key(ctx, 'keyup', ctx.ui.peekButton);
    await drain();
    return {
      peekText,
      held,
      duringHold,
      afterRelease,
      onButton,
      buttonPeek,
      starts: ctx.client.starts.length,
      stops: ctx.client.stops,
      circle: text(ctx.ui.transportBtn),
      running: ctx.hooks.take().kind === 'running',
    };
  },

  async space_in_guide_while_running_neither_stops_nor_restarts() {
    const ctx = await boot();
    await ctx.startTake();
    const prevented = key(ctx, 'keydown');
    key(ctx, 'keyup');
    await drain();
    return {
      prevented,
      starts: ctx.client.starts.length,
      stops: ctx.client.stops,
      circle: text(ctx.ui.transportBtn),
    };
  },

  async press_and_hold_peeks_in_glance() {
    const ctx = await boot();
    await ctx.click(ctx.ui.feedbackButtons.glance);
    await ctx.startTake();
    pointer(ctx, 'pointerdown', ctx.ui.peekButton);
    const onButton = peeking(ctx);
    pointer(ctx, 'pointerup', ctx.ui.peekButton);
    const released = peeking(ctx);
    const plot = ctx.state.gauges[0].root.querySelector('.lg-plot');
    pointer(ctx, 'pointerdown', plot);
    const onGauge = peeking(ctx);
    pointer(ctx, 'pointercancel', plot);
    const cancelled = peeking(ctx);
    return { onButton, released, onGauge, cancelled };
  },

  // Stop, the take saved as held job-1, and its take log still flushing when 120 s have passed:
  // the take ends once, into one recap whose Save submits job-1.
  async take_log_flush_outlasting_the_limit_ends_the_take_once() {
    let ends = 0;
    const live = {
      modules: [
        {
          id: 'end-count',
          feature: 'End count',
          onTakeEnd() {
            ends += 1;
          },
        },
      ],
    };
    const ctx = await liveBoot(live);
    await live.startTake();
    // Two seconds of audio, which the save needs at least one of.
    live.pcm(96000);
    for (const f0 of [200, 200, 200, 200, 200]) live.emit({ type: 'packet', packet: voiced(f0) });
    ctx.clock.now += 30_000;
    await ctx.click(ctx.ui.transportBtn);
    live.worklet.port.onmessage({ data: { type: 'flushed', totalFrames: live.frames } });
    const flushing = deferred();
    ctx.client.starts[0].take.flush = () => flushing.promise;
    live.emit({ type: 'stopped', jobId: 'job-1' });
    await drain();
    for (const timer of [...live.timers.values()].filter((t) => t.delay === 120000)) timer.fire();
    await drain();
    flushing.resolve();
    await drain();
    const ended = {
      ends,
      status: text(ctx.ui.status),
      recap: !ctx.ui.recapPanel.hidden,
      stops: live.controls.filter((c) => c === 'stop').length,
    };
    await ctx.click(ctx.ui.saveBtn);
    return { ...ended, submitted: ctx.callsOf('submitHeldJob') };
  },
};
