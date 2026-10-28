// Hear the target cases for practice_flow.mjs: the synthetic vowel sketch beside the gauges, how it
// renders, asks before the browser runtime downloads, locks during a take and reports a failure.
// practice_flow.mjs runs them with its own cases; tests/test_web/test_practice_hear_target_js.py
// asserts on them.

import { defaultBootBodies } from "./boot-fetch.mjs";
import {
  boot, deferred, drain, playing, shown, sketchResult, sketchView, synthesisCapabilities, text, warnLogs,
} from "./practice_flow_fixture.mjs";
import { consentButton } from "./runtime_consent_fixture.mjs";

export const HEAR_TARGET_CASES = {
  async hear_the_target_renders_each_vowel_and_locks_during_a_take() {
    const released = [];
    let renders = 0;
    const ctx = await boot({ ops: {
      getCapabilities: synthesisCapabilities,
      synthesizeSketch: () => {
        renders += 1;
        return Promise.resolve(sketchResult(`blob:sketch-${renders}`, released));
      },
    } });
    const idle = sketchView(ctx);
    await ctx.click(ctx.ui.sketchButtons.i);
    const ee = sketchView(ctx);
    // A reference already playing when Start is pressed stops.
    playing(ctx.ui.sketchAudio);
    await ctx.click(ctx.ui.transportBtn);
    const starting = { ...sketchView(ctx), paused: ctx.ui.sketchAudio.paused };
    ctx.client.cb.onStarted({});
    await drain();
    const running = sketchView(ctx);
    await ctx.click(ctx.ui.transportBtn);
    const finishing = sketchView(ctx);
    ctx.client.cb.onStopped("job-1");
    await drain();
    return {
      idle, ee, starting, running, finishing, recap: sketchView(ctx),
      released, requests: ctx.callsOf("synthesizeSketch"),
    };
  },

  // The browser build: the sketch renders on opening Practice only when the runtime is
  // installed; otherwise, or after the runtime was removed, a vowel press asks first.
  async hear_the_target_asks_before_the_browser_runtime_downloads() {
    const run = async (installed) => {
      let renders = 0;
      const device = { runtimeInstalled: async () => installed.now, runtimeDownloadSize: async () => (installed.now ? 0 : 22_400_000),
        watchRuntimeDownload: () => () => {}, downloadRuntime: async () => { installed.now = true; } };
      const ctx = await boot({
        application: async (M) => { M.installDevice(device); return M.application; },
        ops: {
          getCapabilities: synthesisCapabilities,
          synthesizeSketch: () => { renders += 1; return Promise.resolve(sketchResult(`blob:sketch-${renders}`, [])); },
        },
      });
      await drain();
      const view = () => ({ ...sketchView(ctx), notice: ctx.window.document.querySelector(".va-consent") !== null, requests: ctx.callsOf("synthesizeSketch").length });
      return { ctx, view };
    };

    const fresh = await run({ now: false });
    const freshOpened = fresh.view();
    await fresh.ctx.click(fresh.ctx.ui.sketchButtons.i);
    const freshAsked = fresh.view();
    await fresh.ctx.click(consentButton(fresh.ctx.window.document, "Download and continue"));
    await drain();
    const freshAgreed = fresh.view();

    const installed = { now: true };
    const kept = await run(installed);
    const installedOpened = kept.view();
    installed.now = false; // Settings removed the runtime.
    await kept.ctx.click(kept.ctx.ui.sketchButtons.u);
    const afterRemoval = kept.view();

    // Opened without the runtime, installed from Settings, then back to Practice.
    const later = { now: false };
    const returning = await run(later);
    const beforeInstall = returning.view();
    later.now = true;
    await returning.ctx.navigate("home");
    await returning.ctx.navigate("practice");
    await drain();
    const installedFromSettings = returning.view();
    return { freshOpened, freshAsked, freshAgreed, installedOpened, afterRemoval, beforeInstall, installedFromSettings };
  },

  async hear_the_target_drops_a_render_pending_at_start() {
    const pending = [];
    const released = [];
    const ctx = await boot({ ops: {
      getCapabilities: synthesisCapabilities,
      synthesizeSketch: () => {
        const reply = deferred();
        pending.push(reply);
        return reply.promise;
      },
    } });
    await ctx.click(ctx.ui.transportBtn);
    pending[0].resolve(sketchResult("blob:stale", released));
    await drain();
    const duringTake = { src: ctx.ui.sketchAudio.getAttribute("src"), released: [...released] };
    ctx.client.cb.onStarted({});
    await drain();
    await ctx.click(ctx.ui.transportBtn);
    ctx.client.cb.onStopped("job-1");
    await drain();
    const requestsAfterTake = pending.length;
    pending[1].resolve(sketchResult("blob:fresh", released));
    await drain();
    return { duringTake, requestsAfterTake, afterTake: ctx.ui.sketchAudio.getAttribute("src") };
  },

  async hear_the_target_without_synthesis_or_a_band() {
    const plain = await boot();
    const withoutSynthesis = { shown: shown(plain.ui.sketchBlock), requests: plain.callsOf("synthesizeSketch").length };

    const sessions = defaultBootBodies().sessions;
    const bandless = await boot({
      bodies: { sessions: { ...sessions, targets: { pitch: sessions.targets.pitch } } },
      ops: { getCapabilities: synthesisCapabilities, synthesizeSketch: () => new Promise(() => {}) },
    });
    const missingBand = { shown: shown(bandless.ui.sketchBlock), requests: bandless.callsOf("synthesizeSketch").length };
    await bandless.click(bandless.ui.transportBtn);
    const missingBandDuringTake = shown(bandless.ui.sketchBlock);

    // The server answers synthesis_unavailable when the renderer is missing
    // although the capability said otherwise; the block goes away.
    const reply = deferred();
    const refused = await boot({
      ops: { getCapabilities: synthesisCapabilities, synthesizeSketch: () => reply.promise },
    });
    const beforeRefusal = shown(refused.ui.sketchBlock);
    reply.reject(new refused.M.ApplicationError("synthesis_unavailable", "klattwerk is unavailable", 503));
    await drain();
    const afterRefusal = shown(refused.ui.sketchBlock);
    // /config still lists the renderer on the next visit; the refusal holds.
    await refused.navigate("home");
    await refused.navigate("practice");
    await drain();
    return {
      withoutSynthesis, missingBand, missingBandDuringTake, beforeRefusal, afterRefusal,
      afterRevisit: { shown: shown(refused.ui.sketchBlock), requests: refused.callsOf("synthesizeSketch").length },
      refusalWarnings: warnLogs(refused),
    };
  },

  async hear_the_target_reports_a_failed_render_once() {
    const released = [];
    let renders = 0;
    const ctx = await boot({ ops: {
      getCapabilities: synthesisCapabilities,
      // "ah" renders; every later request fails.
      synthesizeSketch: () => {
        renders += 1;
        return renders === 1
          ? Promise.resolve(sketchResult("blob:ah", released))
          : Promise.reject(new Error("render failed"));
      },
    } });
    await drain();
    playing(ctx.ui.sketchAudio);
    await ctx.click(ctx.ui.sketchButtons.i);
    await drain();
    const afterFailure = {
      renders, note: text(ctx.ui.sketchNote), playerShown: shown(ctx.ui.sketchAudio),
      src: ctx.ui.sketchAudio.getAttribute("src"), paused: ctx.ui.sketchAudio.paused, released: [...released],
    };
    // Picking a vowel asks again.
    await ctx.click(ctx.ui.sketchButtons.i);
    await drain();
    return { afterFailure, rendersAfterPick: renders };
  },
};
