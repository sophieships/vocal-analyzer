// jsdom harness for the saved take's notice in Practice (SYSTEM-STATES.md §2): after Save and
// analyze it follows the analysis to its reading. Usage: node practice_saved_notice.mjs [case...];
// writes {case: observations} as JSON (tests/test_web/test_practice_saved_notice_js.py).

import { exitOnUnhandledRejection } from './app-shell.mjs';
import { boot, closeWindow, drain, runCases, text } from './practice_flow_fixture.mjs';
import { savedNotice } from './saved-notice.mjs';

exitOnUnhandledRejection();

const CASES = {
  // The saved take's notice through queued, transcribing, analyzing and done, and through a
  // failure: its title and caption, its bar and where its action goes at each step. Dismiss and
  // Start take it off the page.
  async save_notice_walk() {
    const progress = (phase, fraction) => ({
      type: 'progress',
      progress: { phase, fraction, message: phase, filename: null },
    });
    const step = (ctx) => {
      const n = savedNotice(ctx.ui);
      return n && { summary: n.summary, bar: n.bar, actions: n.actions };
    };
    // Presses the notice's action and reads where it went, then comes back to Practice.
    const target = async (ctx, label) => {
      const action = Array.from(savedNotice(ctx.ui).node.querySelectorAll('button')).find(
        (b) => text(b) === label
      );
      action.click();
      const hash = ctx.window.location.hash;
      ctx.window.location.hash = 'practice';
      await drain();
      return hash;
    };
    const ctx = await boot();
    await ctx.takeToRecap({ jobId: 'job-7' });
    await ctx.click(ctx.ui.saveBtn);
    const watcher = ctx.watchers[0];
    const steps = { queued: step(ctx) };
    const progressTarget = await target(ctx, 'Open in Recordings');
    watcher.onEvent(progress('transcribing', 0.35));
    await drain();
    steps.transcribing = step(ctx);
    // The bar's notice stays the same node, so a focused action keeps its focus.
    const node = savedNotice(ctx.ui).node;
    watcher.onEvent(progress('analyzing', 0.7));
    await drain();
    steps.analyzing = step(ctx);
    const sameNode = savedNotice(ctx.ui).node === node;
    watcher.onEvent({ type: 'done' });
    await drain();
    steps.done = step(ctx);
    const doneTarget = await target(ctx, 'Open in Recordings');
    const dismiss = Array.from(savedNotice(ctx.ui).node.querySelectorAll('button')).find(
      (b) => text(b) === 'Dismiss'
    );
    dismiss.click();
    await drain();
    const afterDismiss = step(ctx);
    closeWindow(ctx.window);

    const failing = await boot();
    await failing.takeToRecap({ jobId: 'job-8' });
    await failing.click(failing.ui.saveBtn);
    failing.watchers[0].onEvent(progress('transcribing', 0.35));
    failing.watchers[0].onEvent({
      type: 'error',
      error: { code: 'ENGINE_ERROR', message: 'Acoustic worker crashed.' },
    });
    await drain();
    const failed = step(failing);
    const failedTarget = await target(failing, 'Open in Recordings');
    await failing.click(failing.ui.transportBtn);
    const afterStart = step(failing);
    return {
      steps,
      progressTarget,
      doneTarget,
      sameNode,
      afterDismiss,
      failed,
      failedTarget,
      afterStart,
    };
  },

  // The saved note after a linked Save as the job events arrive, and the
  // status of a Start pressed while that analysis runs, in each build.
  async save_follows_analysis() {
    const progress = (phase) => ({
      type: 'progress',
      progress: { phase, fraction: 0, message: phase, filename: null },
    });
    const results = {};
    for (const environment of ['browser', 'http']) {
      const ctx = await boot({ environment });
      await ctx.takeToRecap({ jobId: 'job-1' });
      await ctx.click(ctx.ui.saveBtn);
      const notes = [savedNotice(ctx.ui).summary];
      const watcher = ctx.watchers[0];
      for (const phase of ['queued', 'loading', 'analyzing']) {
        watcher.onEvent(progress(phase));
        await drain();
        notes.push(savedNotice(ctx.ui).summary);
      }
      await ctx.click(ctx.ui.transportBtn);
      const waiting = text(ctx.ui.status);
      ctx.client.cb.onStatus('Requesting microphone…');
      await drain();
      const clientHint = text(ctx.ui.status);
      watcher.onEvent({ type: 'done' });
      watcher.onEvent(progress('analyzing')); // a stale read delivered late
      await drain();
      // Start took the notice off the page; the follow went on to its end without it.
      const afterDone = savedNotice(ctx.ui)?.summary ?? null;
      ctx.client.cb.onStarted({});
      await drain();
      const started = text(ctx.ui.status);
      await ctx.click(ctx.ui.transportBtn);
      ctx.client.cb.onStopped('job-2'); // no voice, so it is discarded without a recap
      await drain();
      await ctx.click(ctx.ui.transportBtn);
      results[environment] = {
        notes,
        noticeAfterDone: afterDone,
        waiting,
        clientHint,
        started,
        afterDoneStart: text(ctx.ui.status),
      };
      closeWindow(ctx.window);
    }
    const failing = await boot({ environment: 'browser' });
    await failing.takeToRecap({ jobId: 'job-1' });
    await failing.click(failing.ui.saveBtn);
    failing.watchers[0].onEvent({
      type: 'error',
      error: { code: 'ENGINE_ERROR', message: 'Acoustic worker crashed.' },
    });
    await drain();
    const failedNotice = savedNotice(failing.ui)?.summary ?? null;
    await failing.click(failing.ui.transportBtn);
    results.failed = { notice: failedNotice, startStatus: text(failing.ui.status) };
    return results;
  },
};

runCases(CASES);
