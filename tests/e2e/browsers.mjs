// Launch options for the browsers under test. Every browser runs muted, so a test that plays a
// recording makes no sound; a muted media element still advances.
export const MUTED = {
  chromium: { args: ['--mute-audio'] },
  firefox: { firefoxUserPrefs: { 'media.volume_scale': '0.0' } },
};

// Chromium's muted launch arguments with a fake microphone that grants itself and plays
// `audioFile` (a WAV file at an absolute path) as the captured audio when one is given.
export function fakeMicrophoneArgs(audioFile) {
  return [
    ...MUTED.chromium.args,
    '--use-fake-device-for-media-stream',
    '--use-fake-ui-for-media-stream',
    ...(audioFile ? [`--use-file-for-fake-audio-capture=${audioFile}`] : []),
  ];
}

// Muted launch options (a worker fixture for `test.use`) that also give the browser a fake
// microphone. Chromium plays `audioFile` (a WAV file) as the captured audio when one is given;
// Firefox's fake device plays a 220 Hz tone, a pitch inside the range the analysis tracks. The
// site may already use the microphone, as after an earlier visit allowed it, so Practice asks
// nothing before a take.
export function fakeMicrophone(audioFile) {
  return [
    async ({ browserName }, use) => {
      if (browserName === 'chromium') {
        await use({ args: fakeMicrophoneArgs(audioFile) });
      } else if (browserName === 'firefox') {
        await use({
          firefoxUserPrefs: {
            ...MUTED.firefox.firefoxUserPrefs,
            'media.navigator.streams.fake': true,
            'media.navigator.permission.disabled': true,
            'permissions.default.microphone': 1,
            'media.navigator.audio.fake_frequency': 220,
          },
        });
      } else await use({});
    },
    { scope: 'worker' },
  ];
}

// Muted launch options (a worker fixture for `test.use`) in which the browser refuses every
// microphone request, as it does after the user denies the permission prompt.
export function deniedMicrophone() {
  return [
    async ({ browserName }, use) => {
      if (browserName === 'chromium') {
        await use({
          args: [
            ...MUTED.chromium.args,
            '--use-fake-device-for-media-stream',
            '--use-fake-ui-for-media-stream=deny',
          ],
        });
      } else if (browserName === 'firefox') {
        await use({
          firefoxUserPrefs: {
            ...MUTED.firefox.firefoxUserPrefs,
            'media.navigator.streams.fake': true,
            'permissions.default.microphone': 2,
          },
        });
      } else await use({});
    },
    { scope: 'worker' },
  ];
}

// Launches Firefox (`playwright.firefox`) muted, as a device whose own setting asks for the
// `scheme` color scheme ('light' or 'dark'). Playwright's Firefox stops applying its emulated color
// scheme once a page sent with Cross-Origin-Opener-Policy: same-origin opens, as every page of a
// release is, and the page then reads the browser's own setting. Chromium and WebKit keep the
// emulated scheme, so `page.emulateMedia` serves them.
export function launchFirefoxWithColorScheme(firefox, scheme) {
  return firefox.launch({
    firefoxUserPrefs: {
      ...MUTED.firefox.firefoxUserPrefs,
      'ui.systemUsesDarkTheme': scheme === 'dark' ? 1 : 0,
    },
  });
}

// An init script (for `context.addInitScript`) that makes the microphone a synthetic voice: a
// sawtooth with a peak of 0.15 whose pitch follows `window.e2eTone`, a list of [Hz, seconds] steps
// that repeats, read each time the page opens the microphone; a 0 Hz step is silence. The
// browser's own device opens and closes first, so the site holds the microphone permission and the
// device names a granted browser lists; use it with `fakeMicrophone()`. The tone goes only into the
// capture stream, never to the speakers.
export function toneMicrophone() {
  window.e2eTone = [[180, 1]];
  const open = navigator.mediaDevices?.getUserMedia?.bind(navigator.mediaDevices);
  if (!open) return;
  navigator.mediaDevices.getUserMedia = async (constraints) => {
    (await open(constraints)).getTracks().forEach((track) => track.stop());
    const context = new AudioContext();
    const voice = context.createOscillator();
    voice.type = 'sawtooth';
    const gain = context.createGain();
    const capture = context.createMediaStreamDestination();
    voice.connect(gain).connect(capture);
    let at = context.currentTime;
    while (at < context.currentTime + 600) {
      for (const [hz, seconds] of window.e2eTone) {
        if (hz > 0) voice.frequency.setValueAtTime(hz, at);
        gain.gain.setValueAtTime(hz > 0 ? 0.15 : 0, at);
        at += seconds;
      }
    }
    voice.start();
    // A context made before the page's first user gesture stays suspended, and its stream silent.
    // The page can stop the track, which closes the context, before the resume settles. The resume
    // then rejects, and left unhandled, the rejection puts the page's error notice above the view.
    context.resume().catch((error) => {
      if (context.state !== 'closed') throw error;
    });
    const [track] = capture.stream.getAudioTracks();
    const stop = track.stop.bind(track);
    // The page can stop the track more than once; the context closes once.
    track.stop = () => {
      stop();
      if (context.state !== 'closed') void context.close();
    };
    return capture.stream;
  };
}

// Makes the microphone of every page `context` opens the synthetic voice of `toneMicrophone`,
// playing `steps` ([Hz, seconds] pairs, 0 Hz for silence). Call it before the context's pages load.
export async function playTone(context, steps) {
  await context.addInitScript(toneMicrophone);
  await context.addInitScript((plan) => {
    window.e2eTone = plan;
  }, steps);
}
