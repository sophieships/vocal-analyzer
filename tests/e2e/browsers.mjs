// Launch options for the browsers under test. Every browser runs muted, so a test that plays a
// recording makes no sound; a muted media element still advances.
export const MUTED = {
  chromium: { args: ['--mute-audio'] },
  firefox: { firefoxUserPrefs: { 'media.volume_scale': '0.0' } },
};

// Muted launch options (a worker fixture for `test.use`) that also give the browser a fake
// microphone. Chromium plays `audioFile` (a WAV file) as the captured audio when one is given;
// Firefox's fake device plays a 220 Hz tone, a pitch inside the range the analysis tracks. The
// site may already use the microphone, as after an earlier visit allowed it, so Practice asks
// nothing before a take.
export function fakeMicrophone(audioFile) {
  return [async ({ browserName }, use) => {
    if (browserName === 'chromium') {
      await use({ args: [...MUTED.chromium.args, '--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream', ...audioFile ? [`--use-file-for-fake-audio-capture=${audioFile}`] : []] });
    } else if (browserName === 'firefox') {
      await use({ firefoxUserPrefs: { ...MUTED.firefox.firefoxUserPrefs, 'media.navigator.streams.fake': true, 'media.navigator.permission.disabled': true, 'permissions.default.microphone': 1, 'media.navigator.audio.fake_frequency': 220 } });
    } else await use({});
  }, { scope: 'worker' }];
}

// Muted launch options (a worker fixture for `test.use`) in which the browser refuses every
// microphone request, as it does after the user denies the permission prompt.
export function deniedMicrophone() {
  return [async ({ browserName }, use) => {
    if (browserName === 'chromium') {
      await use({ args: [...MUTED.chromium.args, '--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream=deny'] });
    } else if (browserName === 'firefox') {
      await use({ firefoxUserPrefs: { ...MUTED.firefox.firefoxUserPrefs, 'media.navigator.streams.fake': true, 'permissions.default.microphone': 2 } });
    } else await use({});
  }, { scope: 'worker' }];
}
