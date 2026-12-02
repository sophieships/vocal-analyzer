// jsdom harness for the saved take's card in Practice (PRACTICE-RESONANCE.md, The saved take's
// card): when a linked Save's analysis finishes, the progress notice is replaced by the card once
// the take's result is read. Usage: node practice_saved_card.mjs [case...]; writes
// {case: observations} as JSON (tests/test_web/test_practice_saved_card_js.py).

import { exitOnUnhandledRejection } from './app-shell.mjs';
import { boot, closeWindow, deferred, drain, runCases, text } from './practice_flow_fixture.mjs';
import { installMicrophone } from './practice_microphone_fixture.mjs';
import { savedNotice } from './saved-notice.mjs';

exitOnUnhandledRejection();

// A saved take's session whose report carries `f1f3` as its resonance_f1_f3 (left out when undefined).
function session(id, f1f3) {
  const result = { analysis: {}, ...(f1f3 === undefined ? {} : { resonance_f1_f3: f1f3 }) };
  return {
    id,
    filename: null,
    label: null,
    timestamp: '2026-01-15T12:00:00Z',
    has_audio: false,
    result,
  };
}

function summary(value_hz, support_s, unavailable_reason = null) {
  return {
    row_estimator: 'timeline_burg_f1_f3_v1',
    series: [],
    summary: {
      estimator: 'timeline_burg_f1_f3_median_v1',
      value_hz,
      support_s,
      unavailable_reason,
    },
  };
}

// What the saved take's notice shows: its summary and actions, and the card's body.
function card(ui) {
  const shown = savedNotice(ui);
  if (!shown) return null;
  const { node } = shown;
  const stat = node.querySelector('.va-notice__body .va-stat');
  const failed = node.querySelector('.va-saved-card__failed');
  return {
    summary: shown.summary,
    actions: shown.actions,
    resonance: stat && {
      label: text(stat.querySelector('.va-stat__label')),
      value: text(stat.querySelector('.va-stat__value')),
      caption: text(stat.querySelector('.va-stat__caption')),
      faint: stat.hasAttribute('data-placeholder'),
    },
    failed: failed && {
      text: text(failed.querySelector('p')),
      buttons: [...failed.querySelectorAll('button')].map(text),
    },
  };
}

function watcherFor(ctx, jobId) {
  const watcher = ctx.watchers.find((w) => w.jobId === jobId);
  if (!watcher) throw new Error(`no watcher for ${jobId}`);
  return watcher;
}

// Save a take into `jobId`; with `finish`, its analysis then reports done.
async function save(ctx, jobId, finish = true) {
  await ctx.takeToRecap({ jobId });
  await ctx.click(ctx.ui.saveBtn);
  if (!finish) return;
  watcherFor(ctx, jobId).onEvent({ type: 'done' });
  await drain();
}

const displayed = (unit) => ({
  preferences: {
    schema_version: 2,
    target_overrides: {},
    layout: {},
    display: { resonance_unit: unit, default_timeline_zoom: 'phrase' },
  },
});

const CASES = {
  // The card's resonance for each result the application can return, in Hz and in cm.
  async card_resonance() {
    const results = {};
    const variants = {
      hz: ['dispersion_hz', summary(1183.4, 141.2)],
      hz_under_a_minute: ['dispersion_hz', summary(1176, 42.4)],
      cm: ['vtl_cm', summary(1190, 141.2)],
      short_support: ['dispersion_hz', summary(null, 0.3, 'short_support')],
      short_support_cm: ['vtl_cm', summary(null, 0.3, 'short_support')],
      no_tracks: ['dispersion_hz', summary(null, 0, 'no_tracks')],
      malformed_tracks: ['dispersion_hz', summary(null, 0, 'malformed_tracks')],
      missing: ['dispersion_hz', undefined],
    };
    for (const [name, [unit, f1f3]] of Object.entries(variants)) {
      const ctx = await boot({
        bodies: displayed(unit),
        ops: { getSession: (id) => Promise.resolve(session(id, f1f3)) },
      });
      await save(ctx, 'job-7');
      results[name] = { ...card(ctx.ui), reads: ctx.callsOf('getSession') };
      closeWindow(ctx.window);
    }
    return results;
  },

  // The progress notice stays while the result is read; a repeated done reads nothing again and
  // the card is put on the page once.
  async repeated_done() {
    const read = deferred();
    const ctx = await boot({ ops: { getSession: () => read.promise } });
    await save(ctx, 'job-7');
    const whileReading = savedNotice(ctx.ui).summary;
    watcherFor(ctx, 'job-7').onEvent({ type: 'done' });
    await drain();
    read.resolve(session('job-7', summary(1183.4, 141.2)));
    await drain();
    const shown = savedNotice(ctx.ui).node;
    const inserted = [];
    new ctx.window.MutationObserver((records) => {
      for (const r of records) for (const n of r.addedNodes) inserted.push(n.className);
    }).observe(ctx.ui.noticeSlot, { childList: true });
    watcherFor(ctx, 'job-7').onEvent({ type: 'done' });
    await drain();
    return {
      whileReading,
      card: card(ctx.ui),
      reads: ctx.callsOf('getSession'),
      notices: ctx.ui.noticeSlot.querySelectorAll('.va-notice').length,
      sameNode: savedNotice(ctx.ui).node === shown,
      insertedAfter: inserted,
    };
  },

  // A newer Save while the older take's result is being read: the older result is dropped and
  // the newer take's notice stays until its own result is read.
  async newer_save_drops_older() {
    const reads = { 'job-1': deferred(), 'job-2': deferred() };
    const ctx = await boot({ ops: { getSession: (id) => reads[id].promise } });
    await save(ctx, 'job-1');
    ctx.hooks.watchSavedAnalysis('job-2', 'Free practice');
    await drain();
    reads['job-1'].resolve(session('job-1', summary(1500, 141.2)));
    await drain();
    const afterOlder = card(ctx.ui);
    watcherFor(ctx, 'job-2').onEvent({ type: 'done' });
    await drain();
    reads['job-2'].resolve(session('job-2', summary(1183.4, 42.4)));
    await drain();
    return { afterOlder, afterNewer: card(ctx.ui), reads: ctx.callsOf('getSession') };
  },

  // A result that cannot be read keeps the title and actions with Retry; Retry reads it again
  // and fills the body in place, focus moving to the card's first action.
  async read_failure_retry() {
    const second = deferred();
    let calls = 0;
    const ctx = await boot({
      ops: {
        getSession: () => (calls++ === 0 ? Promise.reject(new Error('offline')) : second.promise),
      },
    });
    await save(ctx, 'job-7');
    const failed = card(ctx.ui);
    const node = savedNotice(ctx.ui).node;
    const retry = [...node.querySelectorAll('.va-saved-card__failed button')][0];
    retry.focus();
    retry.click();
    await drain();
    const retryDisabled = retry.getAttribute('aria-disabled') === 'true';
    const retryFocused = ctx.window.document.activeElement === retry;
    retry.click();
    second.resolve(session('job-7', summary(1183.4, 141.2)));
    await drain();
    const focused = ctx.window.document.activeElement;
    return {
      failed,
      retryDisabled,
      retryFocused,
      filled: card(ctx.ui),
      sameNode: savedNotice(ctx.ui).node === node,
      focusedAction: node.querySelector('.va-notice__actions').contains(focused)
        ? text(focused)
        : null,
      reads: ctx.callsOf('getSession').length,
    };
  },

  // Start takes the card off the page; a done during a take, or a read that resolves after
  // Start, adds nothing.
  async start_and_running_take() {
    const shownThenStart = await boot();
    await save(shownThenStart, 'job-7');
    const before = card(shownThenStart.ui)?.summary ?? null;
    await shownThenStart.click(shownThenStart.ui.transportBtn);
    const afterStart = card(shownThenStart.ui);
    closeWindow(shownThenStart.window);

    const running = await boot();
    await save(running, 'job-7', false);
    await running.startTake();
    watcherFor(running, 'job-7').onEvent({ type: 'done' });
    await drain();
    const duringTake = { card: card(running.ui), reads: running.callsOf('getSession').length };
    closeWindow(running.window);

    const read = deferred();
    const late = await boot({ ops: { getSession: () => read.promise } });
    await save(late, 'job-7');
    await late.startTake();
    read.resolve(session('job-7', summary(1183.4, 141.2)));
    await drain();
    return { before, afterStart, duringTake, readAfterStart: card(late.ui) };
  },

  // From the press of Start: the card leaves at once for the microphone prompt's notice, and while
  // the prompt is open a done or a read that resolves adds nothing.
  async start_preflight() {
    // The kind and title of the notice in the card's place.
    const heading = (ui) => card(ui)?.summary.split(' | ', 2).join(' | ') ?? null;
    const results = {};
    for (const timing of ['card', 'done', 'read']) {
      const read = deferred();
      const ctx = await boot({ environment: 'browser', ops: { getSession: () => read.promise } });
      await save(ctx, 'job-7', timing !== 'done');
      if (timing === 'card') {
        read.resolve(session('job-7', summary(1183.4, 141.2)));
        await drain();
      }
      const before = card(ctx.ui)?.summary ?? null;
      const mic = { permission: 'prompt', devices: [], hold: deferred() };
      installMicrophone(ctx.window, mic);
      await ctx.click(ctx.ui.transportBtn);
      const afterPress = { take: ctx.hooks.take().kind, notice: heading(ctx.ui) };
      if (timing === 'done') {
        watcherFor(ctx, 'job-7').onEvent({ type: 'done' });
        await drain();
      }
      if (timing === 'read') {
        read.resolve(session('job-7', summary(1183.4, 141.2)));
        await drain();
      }
      results[timing] = {
        before,
        afterPress,
        duringPrompt: heading(ctx.ui),
        reads: ctx.callsOf('getSession').length,
      };
      mic.refuse = 'NotAllowedError';
      mic.hold.resolve();
      await drain();
      closeWindow(ctx.window);
    }
    return results;
  },

  // A Start still waiting on the microphone prompt when Start is pressed again is replaced by the
  // newer press: allowing the microphone starts one take, and the saved take's card stays gone.
  async superseded_start() {
    const ctx = await boot({
      environment: 'browser',
      ops: { getSession: () => Promise.resolve(session('job-7', summary(1180, 42.4))) },
    });
    await save(ctx, 'job-7');
    const before = card(ctx.ui)?.summary ?? null;
    const clients = ctx.clients.length;
    const mic = { permission: 'prompt', devices: [], hold: deferred() };
    installMicrophone(ctx.window, mic);
    await ctx.click(ctx.ui.transportBtn);
    await drain();
    await ctx.click(ctx.ui.transportBtn);
    await drain();
    const waiting = { take: ctx.hooks.take().kind, newClients: ctx.clients.length - clients };
    mic.hold.resolve();
    await drain();
    const allowed = {
      take: ctx.hooks.take().kind,
      newClients: ctx.clients.length - clients,
      card: card(ctx.ui),
    };
    closeWindow(ctx.window);
    return { before, waiting, allowed };
  },

  // Dismiss before done: Practice reads nothing for the take.
  async dismiss_before_done() {
    const ctx = await boot();
    await save(ctx, 'job-7', false);
    const dismiss = [...savedNotice(ctx.ui).node.querySelectorAll('button')].find(
      (b) => text(b) === 'Dismiss'
    );
    await ctx.click(dismiss);
    watcherFor(ctx, 'job-7').onEvent({ type: 'done' });
    await drain();
    return {
      notice: card(ctx.ui),
      reads: ctx.callsOf('getSession'),
      refreshes: ctx.refreshes.studio,
    };
  },

  // A card on the page follows a change of unit in Settings.
  async settings_unit_change() {
    const ctx = await boot({
      ops: { getSession: (id) => Promise.resolve(session(id, summary(1183.4, 141.2))) },
    });
    await save(ctx, 'job-7');
    const before = card(ctx.ui).resonance.value;
    await ctx.navigate('settings');
    const unit = ctx.window.document.querySelector('[aria-label="Resonance unit"]');
    await ctx.click([...unit.querySelectorAll('button')].find((b) => text(b) === 'cm'));
    await ctx.navigate('practice');
    return {
      before,
      saved: ctx.bodies.preferences.display.resonance_unit,
      after: card(ctx.ui).resonance,
      reads: ctx.callsOf('getSession').length,
    };
  },

  // An analysis running at boot (listActiveJobs) is followed by Recordings and puts nothing in
  // Practice: its done reads nothing, alone and after a later Save, whose notice stays.
  async restored_analysis() {
    const results = {};
    for (const withSave of [false, true]) {
      const streams = new Map();
      const ctx = await boot({
        bodies: {
          activeJobs: {
            items: [
              {
                id: 'restored-job',
                name: 'Free practice',
                phase: 'analyzing',
                fraction: 0.5,
                session_id: 'restored-job',
              },
            ],
          },
        },
        beforeParse(window) {
          // The job events of jobs adopted at boot, kept so the case can send them; the fixture's
          // own EventSource stand-in would drop them.
          class Stream {
            constructor(url) {
              this.handlers = new Map();
              streams.set(url, this);
            }
            addEventListener(name, handler) {
              this.handlers.set(name, handler);
            }
            close() {}
            emit(name, body) {
              this.handlers.get(name)?.({ data: JSON.stringify(body) });
            }
          }
          Object.defineProperty(window, 'EventSource', { get: () => Stream, set() {} });
        },
      });
      const stream = [...streams].find(([url]) => url.includes('/jobs/restored-job/events'))?.[1];
      if (!stream) throw new Error('boot did not adopt restored-job');
      stream.emit('progress', { phase: 'analyzing', fraction: 0.6, message: '', filename: null });
      await drain();
      const whileRunning = card(ctx.ui);
      if (withSave) await save(ctx, 'job-7', false);
      const followed = ctx.M.uploadQueue.jobs.has('restored-job');
      stream.emit('done', { job_id: 'restored-job' });
      await drain();
      results[withSave ? 'with_save' : 'alone'] = {
        whileRunning,
        followed,
        finished: !ctx.M.uploadQueue.jobs.has('restored-job'),
        afterDone: card(ctx.ui)?.summary ?? null,
        reads: ctx.callsOf('getSession'),
      };
      closeWindow(ctx.window);
    }
    return results;
  },
};

runCases(CASES);
