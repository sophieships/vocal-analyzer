import { boot, GUIDED_EXERCISES, saved, text } from './practice_flow_fixture.mjs';
import { absentRuntime, readConsent } from './runtime_consent_fixture.mjs';

export const RUNTIME_CONSENT_CASES = {
  async start_needs_no_analyzer() {
    const ctx = await boot();
    const runtime = absentRuntime();
    ctx.M.installDevice(runtime.device);
    await ctx.click(ctx.ui.transportBtn);
    return {
      sheet: readConsent(ctx.window.document) !== null,
      clients: ctx.clients.length,
      checks: runtime.sizes.length,
      downloads: runtime.downloads.length,
    };
  },

  async bundled_save() {
    const ctx = await boot();
    const runtime = absentRuntime();
    ctx.M.installDevice(runtime.device);
    await ctx.takeToRecap();
    await ctx.click(ctx.ui.saveBtn);
    return {
      sheet: !!readConsent(ctx.window.document),
      checks: runtime.sizes.length,
      downloads: runtime.downloads.length,
      ...saved(ctx),
    };
  },

  // A failed exercise load offers Try again; clicking it reloads the list and moves focus to the
  // session entry button.
  async failed_exercises_can_retry() {
    let attempts = 0;
    const ctx = await boot({
      ops: {
        getExercises: async () => {
          attempts += 1;
          if (attempts === 1) throw new Error('Exercises unavailable');
          return GUIDED_EXERCISES;
        },
      },
    });
    const doc = ctx.window.document;
    const failed = {
      retryHidden: ctx.ui.exerciseRetryBtn.hidden,
      retryLabel: text(ctx.ui.exerciseRetryBtn),
      sessionHidden: ctx.ui.sessionEntryBtn.hidden,
    };
    ctx.ui.exerciseRetryBtn.focus();
    await ctx.click(ctx.ui.exerciseRetryBtn);
    return {
      failed,
      attempts,
      retryHiddenAfter: ctx.ui.exerciseRetryBtn.hidden,
      sessionHiddenAfter: ctx.ui.sessionEntryBtn.hidden,
      focusedSessionEntry: doc.activeElement === ctx.ui.sessionEntryBtn,
    };
  },
};
