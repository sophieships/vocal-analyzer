// jsdom harness for the Practice take lifecycle behavior tests.
//
// Usage: node practice_flow.mjs
// Boots the real Practice surface in jsdom and drives it the way a user and
// the realtime transport would: button clicks, select changes, hash
// navigation, and the realtime client's callbacks (onStarted, onPacket,
// onStopped, onDiscarded, onError, onStatus) delivered by a fake client the
// harness installs in place of realtimeClient.create. The application
// operations Practice calls (targets, exercises, preferences, held-job
// submit/delete, practice-record create, job watch) are replaced with
// recording fakes, so a case can assert what was sent and control what comes
// back. Each case runs in its own fresh JSDOM and returns a JSON-able object
// of what the user would see (text, visibility, disabled state) plus the
// recorded calls; tests/test_web/test_practice_flow_js.py asserts on it.
//
// Sibling to practice_recap_flow.mjs (the recap Stop opens, Save and Discard),
// surface_render.mjs (Progress/Practice DOM rendered from seeded state) and
// practice_watcher.mjs (the saved-analysis SSE watcher).

import { exitOnUnhandledRejection } from './app-shell.mjs';
import { defaultBootBodies } from './boot-fetch.mjs';
import {
  closeWindow,
  runCases,
  deferred,
  drain,
  bandLine,
  boot,
  voiced,
  exerciseScore,
  shown,
  text,
  snapshot,
  gauges,
  lastRecord,
  guidedBodies,
  warnLogs,
} from './practice_flow_fixture.mjs';
import { EXERCISE_CASES } from './practice_flow_exercise_cases.mjs';
import { EXERCISE_CONSENT_CASES } from './practice_flow_exercise_consent_cases.mjs';
import { GAUGE_CASES } from './practice_flow_gauge_cases.mjs';
import { GOAL_CASES } from './practice_flow_goal_cases.mjs';
import { RUNNING_CASES } from './practice_flow_running_cases.mjs';
import { RUNTIME_CONSENT_CASES } from './practice_flow_runtime_consent_cases.mjs';
import { SESSION_CASES } from './practice_flow_session_cases.mjs';
import { TAKE_END_CASES } from './practice_flow_take_end_cases.mjs';
import { TAKE_FIGURES_CASES } from './practice_flow_take_figures_cases.mjs';
import { TARGET_CASES } from './practice_flow_target_cases.mjs';
import { VOICING_CASES } from './practice_flow_voicing_cases.mjs';

exitOnUnhandledRejection();

const CASES = {
  ...EXERCISE_CASES,
  ...EXERCISE_CONSENT_CASES,
  ...GAUGE_CASES,
  ...GOAL_CASES,
  ...RUNNING_CASES,
  ...RUNTIME_CONSENT_CASES,
  ...SESSION_CASES,
  ...TAKE_END_CASES,
  ...TAKE_FIGURES_CASES,
  ...TARGET_CASES,
  ...VOICING_CASES,
  async start_request_for_picked_exercise() {
    const ctx = await boot({ bodies: guidedBodies() });
    await ctx.pick('phrase-read');
    await ctx.click(ctx.ui.transportBtn);
    const options = ctx.client.starts[0];
    return {
      exercise: options.config.exercise,
      metrics: options.config.enabled_metrics,
      finalize: options.finalize,
    };
  },

  async start_request_for_free_practice() {
    const ctx = await boot({ bodies: guidedBodies() });
    await ctx.click(ctx.ui.transportBtn);
    const options = ctx.client.starts[0];
    return {
      hasExercise: 'exercise' in options.config,
      metrics: options.config.enabled_metrics,
      finalize: options.finalize,
    };
  },

  async startup_window() {
    const ctx = await boot({ bodies: guidedBodies() });
    const idle = snapshot(ctx);
    await ctx.click(ctx.ui.transportBtn);
    const starting = snapshot(ctx);
    await ctx.click(ctx.ui.transportBtn);
    ctx.client.cb.onStatus('Requesting microphone permission…');
    await drain();
    const preAckStatus = text(ctx.ui.status);
    await ctx.pick('phrase-read');
    const refusedPick = { value: ctx.ui.exerciseSelect.value, title: text(ctx.ui.exerciseTitle) };
    ctx.client.cb.onStarted({});
    await drain();
    const running = snapshot(ctx);
    const entryDisabledWhileRunning = ctx.ui.sessionEntryBtn.disabled;
    ctx.client.cb.onStatus('Live preview running.');
    await drain();
    return {
      idle,
      starting,
      running,
      entryDisabledWhileRunning,
      clients: ctx.clients.length,
      preAckStatus,
      refusedPick,
      statusAfterClientHint: text(ctx.ui.status),
    };
  },

  async double_tap_on_start() {
    const ctx = await boot();
    await ctx.click(ctx.ui.transportBtn);
    ctx.client.cb.onStarted({});
    await drain();
    // The second click of a double click, after a fast started ack.
    ctx.ui.transportBtn.dispatchEvent(
      new ctx.window.MouseEvent('click', { bubbles: true, detail: 2 })
    );
    await drain();
    const afterSecondTap = { ...snapshot(ctx), stops: ctx.client.stops };
    await ctx.click(ctx.ui.transportBtn);
    return { afterSecondTap, laterStops: ctx.client.stops };
  },

  async poor_take_recaps() {
    const ctx = await boot();
    // 5 s of voice in a 30 s take.
    await ctx.takeToRecap({ jobId: 'job-1', seconds: 30 });
    const silent = snapshot(ctx);
    await ctx.discard();
    await ctx.startTake();
    await ctx.sing([200, 200, 200, 200, 200], { input: { clipping_fraction: 0.06 } });
    ctx.clock.now += 5_000;
    await ctx.click(ctx.ui.transportBtn);
    ctx.client.cb.onStopped('job-2');
    await drain();
    const clipped = snapshot(ctx);
    await ctx.discard();
    await ctx.takeToRecap({ jobId: 'job-3', seconds: 5 });
    const fine = snapshot(ctx);
    return { silent, clipped, fine };
  },

  async leave_mid_take_stops_and_keeps_the_recap() {
    const ctx = await boot();
    await ctx.startTake();
    await ctx.sing([200, 200, 200, 200]);
    ctx.clock.now += 12_000;
    await ctx.navigate('progress');
    const stops = ctx.client.stops;
    ctx.client.cb.onStopped('job-4');
    await drain();
    await ctx.navigate('practice');
    return { stops, after: snapshot(ctx) };
  },

  async leave_during_startup_cancels() {
    const results = {};
    const terminals = {
      stopped: (client) => client.cb.onStopped('job-5'),
      discarded: (client) => client.cb.onDiscarded(),
      error: (client) => client.cb.onError('Recording too short.'),
    };
    for (const [name, deliver] of Object.entries(terminals)) {
      const ctx = await boot();
      await ctx.click(ctx.ui.transportBtn);
      await ctx.navigate('progress');
      const stops = ctx.client.stops;
      ctx.client.cb.onStarted({}); // a started ack racing the stop
      await drain();
      const afterAck = snapshot(ctx);
      deliver(ctx.client);
      await drain();
      await ctx.navigate('practice');
      results[name] = {
        stops,
        afterAck,
        after: snapshot(ctx),
        deletes: ctx.callsOf('deleteSession'),
      };
      closeWindow(ctx.window);
    }
    return results;
  },

  async stale_client_cannot_reset_a_newer_take() {
    const ctx = await boot();
    // The first startup is abandoned while its microphone prompt is open: its
    // start promise stays pending until after a newer take is running.
    const firstStart = deferred();
    ctx.startResults.push(firstStart.promise);
    await ctx.click(ctx.ui.transportBtn);
    const first = ctx.client;
    await ctx.navigate('progress');
    first.cb.onStopped(null);
    await drain();
    await ctx.navigate('practice');
    const second = await ctx.startTake();
    // The abandoned startup's late terminals land after the newer take began.
    firstStart.reject(new Error('Permission denied.'));
    first.cb.onError('Permission denied.');
    first.cb.onStopped('job-stale');
    first.cb.onDiscarded();
    first.cb.onStatus('Stale status.');
    await drain();
    const afterStale = snapshot(ctx);
    await ctx.click(ctx.ui.transportBtn);
    return {
      afterStale,
      secondStops: second.stops,
      clients: ctx.clients.length,
      deletes: ctx.callsOf('deleteSession'),
    };
  },

  async loader_holds_until_targets_settle() {
    const targets = deferred();
    const ctx = await boot({ ops: { getTargets: () => targets.promise } });
    const loader = ctx.ui.loader;
    const holding = {
      loaderShown: shown(loader),
      loaderDisplay: loader.style.display,
      loaderRole: loader.getAttribute('role'),
      loaderLabel: loader.getAttribute('aria-label'),
      mainShown: shown(ctx.ui.main),
      transportShown: shown(ctx.ui.transportBtn),
      targetText: text(bandLine(ctx.ui, 'value')),
    };
    targets.resolve(defaultBootBodies().sessions);
    await drain();
    const revealed = {
      loaderShown: shown(loader),
      mainShown: shown(ctx.ui.main),
      transportShown: shown(ctx.ui.transportBtn),
      targetText: text(bandLine(ctx.ui, 'value')),
    };
    // A warm revisit reveals at once even while its refresh is pending.
    ctx.M.application.getTargets = () => new Promise(() => {});
    await ctx.navigate('progress');
    await ctx.navigate('practice');
    return {
      holding,
      revealed,
      revisit: { loaderShown: shown(loader), mainShown: shown(ctx.ui.main) },
    };
  },

  async loader_safety_timer_reveals_a_hung_load() {
    const ctx = await boot({ ops: { getTargets: () => new Promise(() => {}) } });
    const before = shown(ctx.ui.main);
    ctx.safetyTimers.forEach((fire) => fire());
    await drain();
    return { before, after: shown(ctx.ui.main), loaderShown: shown(ctx.ui.loader) };
  },

  async target_refresh_failure_keeps_the_last_band() {
    const ctx = await boot();
    const loaded = snapshot(ctx);
    ctx.M.application.getTargets = () => Promise.reject(new Error('HTTP 500'));
    await ctx.navigate('progress');
    await ctx.navigate('practice');
    return { loaded, after: snapshot(ctx), warnings: warnLogs(ctx) };
  },

  async target_first_load_failure() {
    const ctx = await boot({ ops: { getTargets: () => Promise.reject(new Error('HTTP 500')) } });
    const after = snapshot(ctx);
    const gauge = gauges(ctx)[0];
    await ctx.takeToRecap();
    await ctx.click(ctx.ui.saveBtn);
    const record = lastRecord(ctx);
    return {
      after,
      gauge,
      recap: snapshot(ctx),
      record: {
        target_low: record.target_low,
        target_high: record.target_high,
        percent_in_target: record.percent_in_target,
      },
    };
  },

  async take_keeps_its_bands_until_resolved() {
    const ctx = await boot();
    // A revisit's targets refresh is still in flight when the take starts,
    // and resolves with a moved band mid-take.
    const refresh = deferred();
    ctx.M.application.getTargets = () => refresh.promise;
    await ctx.navigate('progress');
    await ctx.navigate('practice');
    await ctx.startTake();
    const sessions = defaultBootBodies().sessions;
    sessions.targets.pitch = { low: 300, high: 400 };
    refresh.resolve(sessions);
    await drain();
    const midTake = snapshot(ctx);
    await ctx.sing([200, 200, 200, 200, 200]);
    const afterSinging = snapshot(ctx);
    ctx.clock.now += 5_000;
    await ctx.click(ctx.ui.transportBtn);
    ctx.client.cb.onStopped('job-1');
    await drain();
    await ctx.click(ctx.ui.skipRatingBtn);
    const recap = snapshot(ctx);
    await ctx.discard();
    return { midTake, afterSinging, recap, afterDiscard: snapshot(ctx) };
  },

  async failed_startup_thaws_the_bands() {
    const ctx = await boot();
    await ctx.startTake();
    const sessions = defaultBootBodies().sessions;
    sessions.targets.pitch = { low: 300, high: 400 };
    ctx.M.application.getTargets = () => Promise.resolve(sessions);
    await ctx.navigate('progress');
    await ctx.navigate('practice');
    const midTake = snapshot(ctx).targetText;
    ctx.client.cb.onError('Microphone disconnected.');
    await drain();
    return { midTake, afterReset: snapshot(ctx).targetText };
  },

  async exercise_list_failure_retries_on_revisit() {
    let attempt = 0;
    const body = guidedBodies().exercises;
    const ctx = await boot({
      ops: {
        getExercises: () => {
          attempt += 1;
          return attempt === 1 ? Promise.reject(new Error('HTTP 502')) : Promise.resolve(body);
        },
      },
    });
    const options = () => Array.from(ctx.ui.exerciseSelect.options).map((o) => o.value);
    const error = () => (ctx.ui.analyzerCaption.hidden ? null : text(ctx.ui.analyzerCaption));
    const afterFailure = options();
    const firstError = error();
    await ctx.navigate('progress');
    await ctx.navigate('practice');
    const afterRetry = options();
    const retryError = error();
    await ctx.navigate('progress');
    await ctx.navigate('practice');
    return { afterFailure, firstError, afterRetry, retryError, attempts: attempt };
  },

  async rail_describes_the_selected_exercise() {
    const bodies = guidedBodies();
    bodies.exercises.items.find((item) => item.id === 'phrase-read').summary =
      'Read the line, lifting into the last word.';
    const ctx = await boot({ bodies });
    const free = {
      title: text(ctx.ui.exerciseTitle),
      copy: text(ctx.ui.exerciseCopy),
      cueShown: shown(ctx.ui.cueCard),
      copyInPicker: ctx.ui.exercisePicker.contains(ctx.ui.exerciseCopy),
    };
    const contourShown = {};
    for (const id of [
      'sovte-warmup',
      'pitch-glide',
      'resonance-target',
      'carryover-prompt',
      'phrase-read',
    ]) {
      await ctx.pick(id);
      contourShown[id] = shown(ctx.ui.contourStrip);
    }
    return {
      free,
      contourShown,
      picked: {
        title: text(ctx.ui.exerciseTitle),
        copy: text(ctx.ui.exerciseCopy),
        cue: text(ctx.ui.cueText),
        cueShown: shown(ctx.ui.cueCard),
      },
    };
  },

  async ambiguous_pitch_holds_the_gauge() {
    const ctx = await boot();
    await ctx.startTake();
    await ctx.sing([200, 200, 200]);
    const before = gauges(ctx)[0].numeral;
    ctx.clock.now += 500; // past the numeral's refresh pacing
    ctx.client.cb.onPacket(
      voiced(230, { frame: { reasons: ['live_preview', 'pitch_ambiguous'] } })
    );
    await drain();
    return { before, afterAmbiguous: gauges(ctx)[0].numeral };
  },

  async unchanged_live_repaint_writes_nothing() {
    const bodies = {
      ...guidedBodies(),
      preferences: {
        ...defaultBootBodies().preferences,
        layout: { practice: [{ id: 'ring', type: 'ring', fields: ['f0', 'formant_dispersion'] }] },
      },
    };
    const ctx = await boot({ bodies });
    await ctx.pick('sovte-warmup');
    await ctx.startTake();
    [true, true, false, true, true].forEach((hit, i) => {
      ctx.client.cb.onPacket(
        voiced(191, {
          resonance: { formant_dispersion_hz: 1234 },
          exercise: exerciseScore('sovte-warmup', i, hit),
        })
      );
    });
    await drain();
    const observer = new ctx.window.MutationObserver(() => {});
    observer.observe(ctx.window.document.body, {
      subtree: true,
      childList: true,
      attributes: true,
      characterData: true,
    });
    ctx.hooks.renderLive();
    const unchanged = observer.takeRecords().length;
    const durationBefore = text(ctx.ui.transport.root.querySelector('.va-transport__time'));
    ctx.clock.now += 2_000;
    ctx.hooks.renderLive();
    const afterClockTick = observer.takeRecords().length;
    observer.disconnect();
    return {
      gauges: ctx.state.gauges.length,
      contourActive: ctx.state.contour.active,
      unchanged,
      durationBefore,
      durationAfter: text(ctx.ui.transport.root.querySelector('.va-transport__time')),
      afterClockTick,
    };
  },
};

runCases(CASES);
