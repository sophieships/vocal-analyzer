// The end of a take as one outcome (#1414): a save that finishes after the finalization limit or
// after a reported failure still reaches the open recap, and a Start in a hidden tab cancels the
// startup. The first two run the real realtime client (practice_live_client.mjs).
// tests/test_web/test_practice_take_end_js.py asserts on them.

import { boot, drain, shown, snapshot, text, voiced } from './practice_flow_fixture.mjs';
import { liveBoot } from './practice_live_client.mjs';

// A voiced take of 30 s, stopped, with every PCM frame flushed: the save is under way.
async function stoppedTake() {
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
  live.pcm(96000);
  for (const f0 of [200, 200, 200, 200, 200]) live.emit({ type: 'packet', packet: voiced(f0) });
  ctx.clock.now += 30_000;
  await ctx.click(ctx.ui.transportBtn);
  live.worklet.port.onmessage({ data: { type: 'flushed', totalFrames: live.frames } });
  await drain();
  return { ctx, live, ends: () => ends };
}

const recapView = (ctx) => ({
  status: text(ctx.ui.status),
  recap: shown(ctx.ui.recapPanel),
  player: !ctx.ui.recapPlayer.root.hidden,
});

export const TAKE_END_CASES = {
  // 120 s pass without the save's answer, so the recap opens without the held take; the save then
  // finishes as held job-late, and the recap takes it.
  async save_after_the_limit_reaches_the_open_recap() {
    const { ctx, live, ends } = await stoppedTake();
    for (const timer of [...live.timers.values()].filter((t) => t.delay === 120000)) timer.fire();
    await drain();
    const limit = recapView(ctx);
    live.emit({ type: 'stopped', jobId: 'job-late' });
    await drain();
    const late = recapView(ctx);
    await ctx.click(ctx.ui.saveBtn);
    return { limit, late, ends: ends(), submitted: ctx.callsOf('submitHeldJob') };
  },

  // The live analysis fails while the take is saved, and the save then finishes as job-after.
  async save_after_a_failure_reaches_the_open_recap() {
    const { ctx, live, ends } = await stoppedTake();
    live.emit({ type: 'error', error: { code: 'LIVE_FAILED', message: 'Live analysis stopped.' } });
    await drain();
    const failed = recapView(ctx);
    live.emit({ type: 'stopped', jobId: 'job-after' });
    await drain();
    const late = recapView(ctx);
    await ctx.click(ctx.ui.saveBtn);
    return { failed, late, ends: ends(), submitted: ctx.callsOf('submitHeldJob') };
  },

  // Start runs while the tab is hidden (the tab was left during the microphone question).
  async start_in_a_hidden_tab_cancels_the_startup() {
    let visibility = 'visible';
    const ctx = await boot({
      beforeParse: (window) =>
        Object.defineProperty(window.document, 'visibilityState', {
          configurable: true,
          get: () => visibility,
        }),
    });
    visibility = 'hidden';
    await ctx.click(ctx.ui.transportBtn);
    const { status, startDisabled, recapShown } = snapshot(ctx);
    return {
      starts: ctx.clients.map((client) => client.starts.length),
      status,
      startDisabled,
      recapShown,
    };
  },
};
