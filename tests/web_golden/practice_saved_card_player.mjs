// jsdom harness for the saved take's card's player in Practice (PRACTICE-RESONANCE.md, The saved
// take's card): it plays the saved recording through the application's session audio, reads
// "No audio" without it, and releases the audio when the card is replaced or dismissed, at Start
// and when Practice is left. Nothing plays a sound: play and load are stubs, and pause is the
// shared media stub, which records each call.
// Usage: node practice_saved_card_player.mjs [case...]; writes {case: observations} as JSON
// (tests/test_web/test_practice_saved_card_player_js.py).

import { exitOnUnhandledRejection, holdTimeouts } from './app-shell.mjs';
import { boot, closeWindow, deferred, drain, runCases, text } from './practice_flow_fixture.mjs';
import { absentRuntime, consentButton } from './runtime_consent_fixture.mjs';
import { savedNotice } from './saved-notice.mjs';
import { installMediaStubs } from './media-stubs.mjs';

exitOnUnhandledRejection();

const DURATION_S = 83.4;
// AudioController's metadata timeout.
const LOAD_TIMEOUT_MS = 10000;

// Boots Practice with a recorded media element: every Audio the page makes, the plays and pauses
// it asks for, the source each play was asked of, each session audio it gets with the number of times it was released, and the
// metadata timers it sets (held, never run unless a case runs one). `getArtifact(artifact, signal)`, when
// given, answers each session audio request.
async function bootWithAudio({ hasAudio = true, getSession, getArtifact } = {}) {
  const media = { elements: [], artifacts: [], stubs: null, timers: null, playedUrls: [] };
  const ctx = await boot({
    beforeParse(window) {
      const RealAudio = window.Audio;
      window.Audio = function Audio(...args) {
        const node = new RealAudio(...args);
        media.elements.push(node);
        return node;
      };
      media.stubs = installMediaStubs(window);
      const stubbedPlay = window.HTMLMediaElement.prototype.play;
      window.HTMLMediaElement.prototype.play = function () {
        media.playedUrls.push(this.getAttribute('src'));
        return stubbedPlay.call(this);
      };
      media.timers = holdTimeouts(window, LOAD_TIMEOUT_MS);
      window.HTMLMediaElement.prototype.load = function () {};
      // The shell runs a frame as a microtask; a frame asked for from inside one (playback's time
      // loop) waits 16 ms instead, so a playing take cannot starve the event loop.
      let inFrame = false;
      window.requestAnimationFrame = (cb) => {
        const run = () => {
          inFrame = true;
          try {
            cb(window.performance.now());
          } finally {
            inFrame = false;
          }
        };
        if (inFrame) window.setTimeout(run, 16);
        else window.queueMicrotask(run);
        return 0;
      };
    },
    ops: {
      getSession:
        getSession ??
        ((id) =>
          Promise.resolve({
            id,
            filename: null,
            label: null,
            timestamp: '2026-01-15T12:00:00Z',
            has_audio: hasAudio,
            result: null,
          })),
      sessionAudio: (id, signal) => {
        const artifact = {
          url: `blob:audio-${id}-${media.artifacts.length + 1}`,
          releases: 0,
          release() {
            this.releases += 1;
          },
        };
        media.artifacts.push(artifact);
        return getArtifact ? getArtifact(artifact, signal) : Promise.resolve(artifact);
      },
    },
  });
  return { ctx, media };
}

// The newest media element pointed at an artifact gets its metadata, as a browser would fire it.
async function metadata(ctx, media) {
  const node = media.elements.findLast((el) => el.getAttribute('src'));
  Object.defineProperty(node, 'duration', { value: DURATION_S, configurable: true });
  node.dispatchEvent(new ctx.window.Event('loadedmetadata'));
  await drain();
}

function readPlayer(ui) {
  const root = savedNotice(ui)?.node.querySelector('.va-notice__body .va-player');
  if (!root) return null;
  const play = root.querySelector('.va-player__play');
  return {
    now: text(root.querySelector('.va-player__now')),
    total: text(root.querySelector('.va-player__total')),
    play: play.getAttribute('aria-label'),
    playDisabled: play.disabled,
    speed: root.querySelector('.va-player__speed') !== null,
  };
}

// Each session audio the page got: its url and how many times it was released.
function holding(media) {
  return { artifacts: media.artifacts.map((a) => ({ url: a.url, releases: a.releases })) };
}

// The element playing the card's recording: whether it is paused, how many pauses were asked of
// it, and the source it holds.
function element(media, node) {
  return {
    paused: node.paused,
    pauses: media.stubs.paused.filter((el) => el === node).length,
    src: node.getAttribute('src'),
  };
}

// How a screen reader treats a change inside `node`: the politeness of its nearest live region.
function liveness(node) {
  for (let at = node; at; at = at.parentElement) {
    const live = at.getAttribute('aria-live');
    if (live) return live;
    const role = at.getAttribute('role');
    if (role === 'status' || role === 'log') return 'polite';
    if (role === 'alert') return 'assertive';
    if (role === 'timer' || role === 'marquee') return 'off';
  }
  return null;
}

// Presses the card's Play; resolves with the element playing once its play event ran.
async function clickPlay(ctx, media) {
  const node = media.elements.findLast((el) => el.getAttribute('src'));
  const started = new Promise((resolve) => node.addEventListener('play', resolve, { once: true }));
  ctx.ui.noticeSlot.querySelector('.va-player__play').click();
  await started;
  await drain();
  return node;
}

// Loads the card's recording and plays it; resolves with its element once its play event ran.
async function play(ctx, media) {
  await metadata(ctx, media);
  return clickPlay(ctx, media);
}

function session(id) {
  return {
    id,
    filename: null,
    label: null,
    timestamp: '2026-01-15T12:00:00Z',
    has_audio: true,
    result: null,
  };
}

async function saveAndFinish(ctx, jobId = 'job-7') {
  await ctx.takeToRecap({ jobId });
  await ctx.click(ctx.ui.saveBtn);
  ctx.watchers.find((w) => w.jobId === jobId).onEvent({ type: 'done' });
  await drain();
}

function button(ui, label) {
  return [...savedNotice(ui).node.querySelectorAll('button')].find((b) => text(b) === label);
}

const CASES = {
  // The card's player loads the saved recording, shows its length and plays it.
  async plays_the_saved_recording() {
    const { ctx, media } = await bootWithAudio();
    await saveAndFinish(ctx);
    const loading = readPlayer(ctx.ui);
    await metadata(ctx, media);
    const loaded = readPlayer(ctx.ui);
    await clickPlay(ctx, media);
    const node = savedNotice(ctx.ui).node;
    return {
      loading,
      loaded,
      playing: readPlayer(ctx.ui),
      plays: media.stubs.played.length,
      reads: ctx.callsOf('sessionAudio'),
      holding: holding(media),
      announced: {
        title: liveness(node.querySelector('.va-notice__title')),
        clock: liveness(node.querySelector('.va-player__now')),
      },
    };
  },

  // A take without audio: the player reads "No audio", is disabled, and asks for nothing.
  async no_audio() {
    const { ctx, media } = await bootWithAudio({ hasAudio: false });
    await saveAndFinish(ctx);
    ctx.ui.noticeSlot.querySelector('.va-player__play').click();
    await drain();
    return {
      player: readPlayer(ctx.ui),
      reads: ctx.callsOf('sessionAudio'),
      plays: media.stubs.played.length,
    };
  },

  // Dismiss, Start and a newer Save each take the card off the page with its audio.
  async released_with_the_card() {
    const results = {};
    const ways = {
      dismiss: (ctx) => ctx.click(button(ctx.ui, 'Dismiss')),
      start: (ctx) => ctx.click(ctx.ui.transportBtn),
      replaced: async (ctx) => {
        ctx.hooks.watchSavedAnalysis('job-9', 'Free practice');
        await drain();
      },
    };
    for (const [name, leave] of Object.entries(ways)) {
      const { ctx, media } = await bootWithAudio();
      await saveAndFinish(ctx);
      const node = await play(ctx, media);
      const before = { ...holding(media), element: element(media, node) };
      await leave(ctx);
      await drain();
      results[name] = {
        before,
        after: { ...holding(media), element: element(media, node) },
        notice: savedNotice(ctx.ui)?.summary ?? null,
      };
      closeWindow(ctx.window);
    }
    return results;
  },

  // Leaving Practice releases the audio and keeps the card; coming back gets the audio again.
  async released_when_practice_is_left() {
    const { ctx, media } = await bootWithAudio();
    await saveAndFinish(ctx);
    const node = await play(ctx, media);
    await ctx.navigate('recordings');
    await drain();
    const away = {
      holding: holding(media),
      player: readPlayer(ctx.ui),
      element: element(media, node),
    };
    await ctx.navigate('practice');
    await drain();
    await metadata(ctx, media);
    return {
      away,
      back: { holding: holding(media), player: readPlayer(ctx.ui) },
      reads: ctx.callsOf('sessionAudio').length,
    };
  },

  // A card made while Practice is hidden gets no audio until Practice shows.
  async finished_while_away() {
    const { ctx, media } = await bootWithAudio();
    await ctx.takeToRecap({ jobId: 'job-7' });
    await ctx.click(ctx.ui.saveBtn);
    await ctx.navigate('recordings');
    ctx.watchers.find((w) => w.jobId === 'job-7').onEvent({ type: 'done' });
    await drain();
    const away = { reads: ctx.callsOf('sessionAudio').length, player: readPlayer(ctx.ui) };
    await ctx.navigate('practice');
    await metadata(ctx, media);
    return {
      away,
      back: { reads: ctx.callsOf('sessionAudio').length, player: readPlayer(ctx.ui) },
    };
  },

  // A failed read has no player; Retry fills in the resonance and the player.
  async player_after_retry() {
    let calls = 0;
    const { ctx, media } = await bootWithAudio({
      getSession: (id) =>
        calls++ === 0
          ? Promise.reject(new Error('offline'))
          : Promise.resolve({
              id,
              filename: null,
              label: null,
              timestamp: '2026-01-15T12:00:00Z',
              has_audio: true,
              result: null,
            }),
    });
    await saveAndFinish(ctx);
    const failed = readPlayer(ctx.ui);
    await ctx.click(button(ctx.ui, 'Retry'));
    await metadata(ctx, media);
    return { failed, filled: readPlayer(ctx.ui), reads: ctx.callsOf('sessionAudio') };
  },
  // Start pressed while the play is on: the card and its audio go at the press, whatever Start then
  // waits for (the analyzer check, the download question, the microphone prompt), and stay gone
  // when that start is given up.
  async start_while_start_waits() {
    const results = {};
    const ways = {
      // The analyzer check has not answered yet.
      async analyzer_check(ctx) {
        const check = deferred();
        ctx.M.installDevice({
          runtimeInstalled: () => check.promise,
          runtimeDownloadSize: async () => 0,
          earlierRuntimeStored: async () => false,
        });
        await ctx.click(ctx.ui.transportBtn);
        return () => {
          check.reject(new Error('offline'));
        };
      },
      // The download question is open; the person answers Not now.
      async download_question(ctx) {
        ctx.M.installDevice(absentRuntime().device);
        await ctx.click(ctx.ui.transportBtn);
        await drain();
        return () => ctx.click(consentButton(ctx.window.document, 'Not now'));
      },
      // The browser's microphone prompt is open; the person blocks it.
      async microphone_prompt(ctx) {
        const answer = deferred();
        Object.defineProperty(ctx.window, 'isSecureContext', { configurable: true, value: true });
        Object.defineProperty(ctx.window.navigator, 'mediaDevices', {
          configurable: true,
          value: {
            getUserMedia: () => answer.promise,
            enumerateDevices: async () => [],
            addEventListener() {},
          },
        });
        Object.defineProperty(ctx.window.navigator, 'permissions', {
          configurable: true,
          value: { query: async () => ({ state: 'prompt' }) },
        });
        ctx.window.AudioWorkletNode = class {};
        ctx.window.AudioContext = class {};
        await ctx.click(ctx.ui.transportBtn);
        await drain();
        return () => {
          answer.reject(
            Object.assign(new ctx.window.Error('blocked'), { name: 'NotAllowedError' })
          );
        };
      },
    };
    for (const [name, wait] of Object.entries(ways)) {
      const { ctx, media } = await bootWithAudio();
      await saveAndFinish(ctx);
      const node = await play(ctx, media);
      const clients = ctx.clients.length;
      const giveUp = await wait(ctx);
      await drain();
      const waiting = {
        ...holding(media),
        element: element(media, node),
        player: readPlayer(ctx.ui),
        clients: ctx.clients.length - clients,
      };
      await giveUp();
      await drain();
      results[name] = {
        waiting,
        givenUp: {
          ...holding(media),
          element: element(media, node),
          player: readPlayer(ctx.ui),
          clients: ctx.clients.length - clients,
        },
      };
      closeWindow(ctx.window);
    }
    return results;
  },

  // An artifact that arrives after its load was given up (Practice left and shown again) is
  // released once and never played; the newer one is the card's.
  async late_artifact() {
    const pending = [];
    const canceled = [];
    const { ctx, media } = await bootWithAudio({
      getArtifact(artifact, signal) {
        const gate = deferred();
        pending.push(() => gate.resolve(artifact));
        signal?.addEventListener('abort', () => canceled.push(artifact.url), { once: true });
        return gate.promise;
      },
    });
    await saveAndFinish(ctx);
    await ctx.navigate('recordings');
    const canceledOnLeave = [...canceled];
    await ctx.navigate('practice');
    pending[1]();
    await drain();
    await metadata(ctx, media);
    pending[0]();
    await drain();
    const shown = { ...holding(media), player: readPlayer(ctx.ui) };
    await clickPlay(ctx, media);
    const played = [...media.playedUrls];
    await ctx.click(button(ctx.ui, 'Dismiss'));
    await drain();
    return { requested: pending.length, canceledOnLeave, shown, played, dismissed: holding(media) };
  },

  // A session read, first or by Retry, that answers after the card left the page asks for no audio.
  async late_session_read() {
    const results = {};
    const ways = {
      dismiss: (ctx) => ctx.click(button(ctx.ui, 'Dismiss')),
      start: (ctx) => ctx.click(ctx.ui.transportBtn),
    };
    for (const retry of [false, true]) {
      for (const [name, leave] of Object.entries(ways)) {
        const read = deferred();
        let reads = 0;
        const { ctx, media } = await bootWithAudio({
          getSession: () =>
            ++reads === 1 && retry ? Promise.reject(new Error('offline')) : read.promise,
        });
        await ctx.takeToRecap({ jobId: 'job-7' });
        await ctx.click(ctx.ui.saveBtn);
        ctx.watchers.find((w) => w.jobId === 'job-7').onEvent({ type: 'done' });
        await drain();
        if (retry) await ctx.click(button(ctx.ui, 'Retry'));
        await leave(ctx);
        read.resolve(session('job-7'));
        await drain();
        results[(retry ? 'retry_' : 'read_') + name] = {
          reads,
          audioReads: ctx.callsOf('sessionAudio').length,
          player: readPlayer(ctx.ui),
          artifacts: media.artifacts.length,
        };
        closeWindow(ctx.window);
      }
    }
    return results;
  },

  // Practice left while the recording's metadata loads: the load ends with its request and its
  // timeout, quietly. Shown again, a new load on its own element is the one that plays.
  async left_while_metadata_loads() {
    const { ctx, media } = await bootWithAudio();
    await ctx.takeToRecap({ jobId: 'job-7' });
    await ctx.click(ctx.ui.saveBtn);
    const earlier = new Set(media.timers.keys());
    ctx.watchers.find((w) => w.jobId === 'job-7').onEvent({ type: 'done' });
    await drain();
    const first = media.elements.findLast((el) => el.getAttribute('src'));
    const timers = () => [...media.timers.keys()].filter((key) => !earlier.has(key)).length;
    const loading = { timers: timers(), src: first.getAttribute('src') };
    await ctx.navigate('recordings');
    await drain();
    const away = { timers: timers(), src: first.getAttribute('src'), ...holding(media) };
    await ctx.navigate('practice');
    await drain();
    await metadata(ctx, media);
    await clickPlay(ctx, media);
    const now = media.elements.findLast((el) => el.getAttribute('src'));
    return {
      loading,
      away,
      back: {
        ...holding(media),
        player: readPlayer(ctx.ui),
        played: media.playedUrls,
        newElement: now !== first,
      },
      warnings: ctx.logs
        .filter(([level, line]) => level === 'warn' && line.includes('audio'))
        .map(([, line]) => line),
    };
  },

  // A change of unit in Settings while the recording plays redraws the value and keeps the player:
  // the same audio, still playing, at the same position.
  async unit_change_keeps_playing() {
    const { ctx, media } = await bootWithAudio();
    await saveAndFinish(ctx);
    const node = await play(ctx, media);
    node.currentTime = 12.5;
    const playerRoot = ctx.ui.noticeSlot.querySelector('.va-player');
    const value = () =>
      text(ctx.ui.noticeSlot.querySelector('.va-saved-card__resonance').firstElementChild);
    const before = value();
    await ctx.M.prefs.patch({ display: { resonance_unit: 'vtl_cm' } });
    await drain();
    return {
      value: [before, value()],
      samePlayer: ctx.ui.noticeSlot.querySelector('.va-player') === playerRoot,
      position: node.currentTime,
      element: element(media, node),
      ...holding(media),
      audioReads: ctx.callsOf('sessionAudio').length,
      player: readPlayer(ctx.ui),
    };
  },
};

runCases(CASES);
