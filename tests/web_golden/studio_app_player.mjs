// jsdom cases for the reading's Player following its audio element: a pause the page did
// not make (media keys, a device change) shows Play, a press while play() is pending pauses, and
// a play() that a pause interrupted shows no notice.
//
// Usage: node studio_app_player.mjs <case>   (prints "OK" on success)

import assert from 'node:assert';

import { exitOnUnhandledRejection } from './app-shell.mjs';
import { jsonResponse } from './boot-fetch.mjs';
import { sessionPayload } from './studio_app_fixture.mjs';
import {
  FakeServer,
  TWO,
  boot,
  drain,
  notices,
  openSessions,
  runCase,
  setHash,
} from './studio_app_harness.mjs';

exitOnUnhandledRejection();

// s1 opened with its audio attached.
async function openWithAudio(prepare = () => {}) {
  const server = new FakeServer(TWO);
  server.handlers.push(async (method, path) => {
    if (method === 'GET' && path === '/api/v1/sessions/s1')
      return jsonResponse({ ...sessionPayload('s1'), has_audio: true });
    if (method === 'HEAD' && path === '/api/v1/sessions/s1/audio')
      return new Response(null, { status: 200 });
    return undefined;
  });
  const booted = await boot(server);
  prepare(booted.window);
  await setHash(booted.window, 'recordings/s1');
  assert.deepStrictEqual(openSessions(booted.doc), ['s1']);
  // The shell runs frames as microtasks (app-shell.mjs), which a playing reading's frame loop would never leave.
  booted.window.requestAnimationFrame = (cb) =>
    booted.window.setTimeout(() => cb(booted.window.performance.now()), 16);
  return booted;
}
const playButton = (doc) => doc.getElementById('play-btn');
function pressSpace(window, doc) {
  doc.dispatchEvent(
    new window.KeyboardEvent('keydown', { code: 'Space', key: ' ', bubbles: true })
  );
}

// A pause from outside the page: the transport shows Play and the next Space plays.
async function pauseFromOutside() {
  const { window, doc, media } = await openWithAudio();
  playButton(doc).click();
  await drain();
  assert.strictEqual(playButton(doc).getAttribute('aria-label'), 'Pause');
  const element = media.played.at(-1);
  media.setPaused(element, true);
  await drain();
  assert.strictEqual(
    playButton(doc).getAttribute('aria-label'),
    'Play',
    "the transport follows the element's pause"
  );
  const plays = media.played.length;
  const pauses = media.paused.length;
  pressSpace(window, doc);
  await drain();
  assert.strictEqual(media.played.length, plays + 1, 'the next Space plays');
  assert.strictEqual(media.paused.length, pauses, 'and does not pause again');
  assert.strictEqual(playButton(doc).getAttribute('aria-label'), 'Pause');
}

// Two quick presses while play() is pending end paused, with one pause() call.
async function pressWhilePending() {
  const { doc, media } = await openWithAudio();
  let start;
  media.answer = () =>
    new Promise((resolve) => {
      start = resolve;
    });
  const pauses = media.paused.length;
  playButton(doc).click();
  await drain();
  playButton(doc).click();
  await drain();
  start();
  await drain();
  assert.strictEqual(media.paused.length, pauses + 1, 'the second press pauses');
  assert.strictEqual(media.played.at(-1).paused, true, 'the element ends paused');
  assert.strictEqual(playButton(doc).getAttribute('aria-label'), 'Play');
}

// A play() that a pause interrupted rejects with AbortError: no notice.
async function interruptedPlay() {
  const { window, doc, media } = await openWithAudio();
  media.answer = (element) => {
    media.setPaused(element, true);
    return Promise.reject(
      new window.DOMException(
        'The play() request was interrupted by a call to pause().',
        'AbortError'
      )
    );
  };
  playButton(doc).click();
  await drain();
  assert.deepStrictEqual(notices(doc), [], 'an interrupted play shows no notice');
  assert.strictEqual(playButton(doc).getAttribute('aria-label'), 'Play');
}

async function playerFollowsTheElement() {
  await pauseFromOutside();
  await pressWhilePending();
  await interruptedPlay();
}

// Key seeks made before the audio's metadata arrives move the audio once it does, even when a frame
// of playback reported the time 0 between them.
async function seekBeforeMetadata() {
  let loading;
  const { window, doc } = await openWithAudio(({ HTMLMediaElement }) => {
    const position = new WeakMap();
    Object.defineProperties(HTMLMediaElement.prototype, {
      duration: { configurable: true, get: () => 3 },
      currentTime: {
        configurable: true,
        get() {
          return position.get(this) ?? 0;
        },
        set(time) {
          position.set(this, time);
        },
      },
    });
    HTMLMediaElement.prototype.load = function () {
      loading = this;
    };
  });
  const scrub = doc.getElementById('scrub');
  scrub.dispatchEvent(new window.KeyboardEvent('keydown', { key: 'ArrowRight', bubbles: true }));
  assert.strictEqual(scrub.getAttribute('aria-valuenow'), '1');
  assert.strictEqual(loading.currentTime, 0, 'nothing to seek yet');
  const end = Date.now() + 40;
  Object.defineProperty(loading, 'paused', { get: () => Date.now() > end });
  loading.dispatchEvent(new window.Event('play'));
  await new Promise((resolve) => setTimeout(resolve, 60));
  scrub.dispatchEvent(new window.KeyboardEvent('keydown', { key: 'ArrowRight', bubbles: true }));
  assert.strictEqual(scrub.getAttribute('aria-valuenow'), '2');
  loading.dispatchEvent(new window.Event('loadedmetadata'));
  await drain();
  assert.strictEqual(loading.currentTime, 2, 'the audio starts where the seeks left the cursor');
  assert.strictEqual(scrub.getAttribute('aria-valuenow'), '2');
}

const CASES = {
  'seek-before-metadata': seekBeforeMetadata,
  'player-follows-the-element': playerFollowsTheElement,
};

runCase(CASES, process.argv[2]);
