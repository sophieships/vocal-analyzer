// jsdom harness for what interrupts a Practice take: the microphone's own states (the sheet
// before the browser's prompt, a blocked or missing microphone, the Mic picker and idle level),
// a take that ended without Stop and kept its audio, and a take that heard no voice.
//
// Usage: node practice_interruption_flow.mjs [case ...]
// Boots the real Practice surface through practice_flow_fixture.mjs, as practice_flow.mjs does,
// and writes {case: observations} as JSON; tests/test_web/test_practice_interruptions_js.py
// asserts on it.

import { exitOnUnhandledRejection } from './app-shell.mjs';
import {
  boot,
  confirmButton,
  drain,
  lastRecord,
  runCases,
  snapshot,
  text,
} from './practice_flow_fixture.mjs';
import { MICROPHONE_CASES } from './practice_microphone_cases.mjs';
import { interruptionView, press } from './practice_notices.mjs';

exitOnUnhandledRejection();

const CASES = {
  ...MICROPHONE_CASES,

  // A take that heard no voice is discarded and ends in a notice in place of the recap; Back to
  // exercises closes it and returns to Idle with Start on the circle.
  async no_voice_take_ends_without_a_recap() {
    const ctx = await boot();
    await ctx.startTake();
    ctx.clock.now += 3_000;
    await ctx.click(ctx.ui.transportBtn);
    ctx.client.cb.onStopped('job-4');
    await drain();
    const empty = {
      ...snapshot(ctx),
      ...interruptionView(ctx),
      deleted: ctx.callsOf('deleteSession'),
    };
    await press(ctx, ctx.ui.noticeSlot, 'Back to exercises');
    const back = {
      ...interruptionView(ctx),
      focused: ctx.window.document.activeElement === ctx.ui.exerciseSelect,
    };
    return { empty, back };
  },

  async connection_drop_after_voice_keeps_the_take() {
    const ctx = await boot();
    await ctx.startTake();
    await ctx.sing([200, 200, 200, 200]);
    ctx.clock.now += 20_000;
    ctx.client.cb.onError('Connection lost.');
    await drain();
    const interrupted = { ...snapshot(ctx), ...interruptionView(ctx) };
    await press(ctx, ctx.ui.noticeSlot, 'Review the take');
    const recap = {
      ...snapshot(ctx),
      ...interruptionView(ctx),
      focused: ctx.window.document.activeElement === ctx.ui.recapPanel,
    };
    await ctx.click(ctx.ui.saveBtn);
    return { interrupted, recap, submitted: ctx.callsOf('submitHeldJob'), record: lastRecord(ctx) };
  },

  async interrupted_take_is_kept_with_its_notice() {
    const ctx = await boot();
    await ctx.startTake();
    await ctx.sing([200, 200, 200, 200]);
    ctx.clock.now += 20_000;
    ctx.client.cb.onStopped('job-7', {
      message: 'Recording reached the 10-minute limit.',
      cause: 'failure',
    });
    await drain();
    const interrupted = { ...snapshot(ctx), ...interruptionView(ctx) };
    // On phones the same choice sits in the action bar; its Review the take opens the recap too.
    await press(
      ctx,
      ctx.window.document.querySelector('.va-action-bar:not(.va-action-bar--recap)'),
      'Review the take'
    );
    const recap = {
      ...snapshot(ctx),
      ...interruptionView(ctx),
      focused: ctx.window.document.activeElement === ctx.ui.recapPanel,
    };
    await ctx.click(ctx.ui.saveBtn);
    return { interrupted, recap, submitted: ctx.callsOf('submitHeldJob'), record: lastRecord(ctx) };
  },

  // A take that ended when the tab was hidden is a warning, and its Discard, confirmed, deletes the take.
  async hidden_tab_take_is_discarded_from_its_notice() {
    const ctx = await boot();
    await ctx.startTake();
    await ctx.sing([200, 200, 200, 200]);
    ctx.clock.now += 20_000;
    ctx.client.cb.onStopped('job-8', {
      message: 'Recording stopped when the tab became inactive.',
      cause: 'tab-hidden',
    });
    await drain();
    const interrupted = { ...snapshot(ctx), ...interruptionView(ctx) };
    await press(ctx, ctx.ui.noticeSlot, 'Discard');
    // The take was never saved, so the Confirm sheet asks first.
    await ctx.click(confirmButton(ctx.window, 'Discard the take'));
    const after = {
      ...snapshot(ctx),
      ...interruptionView(ctx),
      focused: ctx.window.document.activeElement === ctx.ui.exerciseSelect,
    };
    return {
      interrupted,
      after,
      deleted: ctx.callsOf('deleteSession'),
      submitted: ctx.callsOf('submitHeldJob'),
    };
  },

  // A take whose audio could not be saved arrives with onError's `recording`,
  // after voice (the interruption notice opens) and before any voice (the transport resets).
  async unsaved_take_is_offered_for_download() {
    const results = {};
    for (const [name, voiceFirst] of [
      ['afterVoice', true],
      ['beforeVoice', false],
    ]) {
      const ctx = await boot();
      const downloads = [];
      ctx.window.URL.createObjectURL = (blob) => {
        downloads.push({ size: blob.size, type: blob.type });
        return 'blob:take';
      };
      ctx.window.URL.revokeObjectURL = () => {};
      ctx.window.HTMLAnchorElement.prototype.click = function () {
        downloads.at(-1).href = this.getAttribute('href');
        downloads.at(-1).filename = this.download;
      };
      await ctx.startTake();
      if (voiceFirst) await ctx.sing([200, 200, 200, 200]);
      const recording = new ctx.window.File(
        [new Uint8Array(44 + 32000 * 2)],
        'realtime-session.wav',
        { type: 'audio/wav' }
      );
      ctx.client.cb.onError(
        'The recording could not be saved. Browser storage is full. Download the take to keep it.',
        recording
      );
      await drain();
      // After voice the download sits in the interruption notice; before it, beside the status line.
      const button = [
        ...(voiceFirst ? ctx.ui.noticeSlot : ctx.ui.status).querySelectorAll('button'),
      ].filter((node) => text(node) === 'Download the take');
      const after = { ...snapshot(ctx), ...interruptionView(ctx) };
      if (button.length) await ctx.click(button[0]);
      results[name] = {
        after,
        buttons: button.map((node) => text(node)),
        downloads,
        submitted: ctx.callsOf('submitHeldJob'),
      };
    }
    return results;
  },

  // Stop on a take under one second: the save refuses it, which is no interruption, so the recap
  // shows with the refusal in the status line.
  async refused_save_after_stop_shows_the_recap() {
    const ctx = await boot();
    await ctx.startTake();
    await ctx.sing([200, 200]);
    ctx.clock.now += 800;
    await ctx.click(ctx.ui.transportBtn);
    ctx.client.cb.onError('Record at least one second before saving.');
    await drain();
    return { after: { ...snapshot(ctx), ...interruptionView(ctx) } };
  },

  async error_before_voice_resets() {
    const ctx = await boot();
    await ctx.startTake();
    ctx.client.cb.onError('Microphone disconnected.');
    await drain();
    return { after: { ...snapshot(ctx), ...interruptionView(ctx) } };
  },
};

runCases(CASES);
