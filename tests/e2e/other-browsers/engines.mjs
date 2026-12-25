// What lets one test run in Chromium, Firefox and WebKit: a profile whose origin private file
// system works, and a microphone that needs no device.
import { expect as baseExpect, test as base } from '@playwright/test';
import { fakeMicrophone, playTone } from '../browsers.mjs';
import { skipFirstRun } from '../fixtures.mjs';

export const expect = baseExpect.configure({ timeout: 15_000 });

// Playwright's WebKit refuses every microphone request, so this stands in for the device: a sawtooth
// at `hz` that goes only into the captured stream. WebKit runs an audio context only after a press,
// so a stream that Practice opens for its idle level starts at the first one. (`playTone` resumes
// at once, which WebKit rejects, and the rejection puts the application's error notice up.)
export function steadyVoice(hz) {
  // On the prototype: WebKit can collect the `navigator.mediaDevices` object and hand out a new one,
  // and a function set on the object itself is then gone.
  MediaDevices.prototype.getUserMedia = async () => {
    const context = new AudioContext();
    const voice = new OscillatorNode(context, { type: 'sawtooth', frequency: hz });
    const capture = context.createMediaStreamDestination();
    voice.connect(new GainNode(context, { gain: 0.15 })).connect(capture);
    voice.start();
    // The press that starts a take also closes the idle stream, which rejects a pending resume.
    const run = () => context.resume().catch(() => {});
    if (navigator.userActivation.hasBeenActive) run();
    else window.addEventListener('click', run, { once: true, capture: true });
    const [track] = capture.stream.getAudioTracks();
    const stop = track.stop.bind(track);
    track.stop = () => {
      stop();
      if (context.state !== 'closed') void context.close();
    };
    return capture.stream;
  };
}

// Makes the microphone of every page `context` opens a voice at `hz`. Call it before they load.
export const speak = (context, browserName, hz) =>
  browserName === 'webkit' ? context.addInitScript(steadyVoice, hz) : playTone(context, [[hz, 1]]);

// Every media element plays muted, because WebKit has no launch option that mutes it, and is
// listed in `window.playedMedia` when it starts.
function muteMedia() {
  const play = HTMLMediaElement.prototype.play;
  window.playedMedia = [];
  HTMLMediaElement.prototype.play = function () {
    this.muted = true;
    window.playedMedia.push(this);
    return play.call(this);
  };
}

export const test = base.extend({
  // WebKit refuses the origin private file system, where the application keeps recordings, in the
  // ephemeral context `newContext` makes, and allows it in a persistent one. An empty path is a
  // fresh temporary profile, so every context still starts empty.
  browser: [
    async ({ browser, browserName, headless }, use) => {
      if (browserName === 'webkit')
        browser.newContext = (options) =>
          browser.browserType().launchPersistentContext('', { headless, ...options });
      await use(browser);
    },
    { scope: 'worker' },
  ],
  launchOptions: fakeMicrophone(),
  firstRun: [false, { option: true }],
  context: async ({ context, firstRun }, use) => {
    if (!firstRun) await context.addInitScript(skipFirstRun);
    await context.addInitScript(muteMedia);
    await use(context);
  },
  // Errors no code caught, on any page of the test's context.
  uncaught: async ({ context }, use) => {
    const errors = [];
    context.on('weberror', (error) => errors.push(String(error.error())));
    await use(errors);
  },
});

// How far the page scrolls sideways, in px. A page that fits gives 0.
export const sidewaysScroll = (page) =>
  page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
