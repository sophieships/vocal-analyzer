// The booted Practice surface on Resonance target with its vowel chains, saved takes and microphones.
import { starterLibrary } from './browser-application-fixture.ts';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { boot, drain } from './practice-registry-fixture.mjs';
import { installMicrophone } from '../web_golden/practice_microphone_fixture.mjs';
import { openTakeSettings } from '../web_golden/practice-take-settings.mjs';

export const catalog = JSON.parse(
  readFileSync(new URL('../../web/app/application/catalog.json', import.meta.url))
);
const starters = (await starterLibrary()).items;
const starter = (id) => starters.find((item) => item.id === id);

// The tag a take from input `id` saves: a digest of the browser's salt and the input's id.
export const tagOf = (id) =>
  createHash('sha256')
    .update(JSON.stringify(['salt', id]))
    .digest('hex')
    .slice(0, 32);

// `inputs` are the microphones this browser lists, the first in use; `sessions` maps an analysis to
// the input its take used, to null when the analysis has no setup tag, or to undefined when the list
// gives it without its audio details, as for an analysis that could not be read. `storage` is the
// IndexedDB of an earlier page.
export async function setup(
  t,
  records = [],
  { inputs = [], sessions = {}, permission = 'granted', storage = null } = {}
) {
  const c = await boot(t, undefined, { storage });
  const mic = {
    permission,
    amplitude: 0,
    devices: inputs.map((id) => input(id)),
  };
  if (inputs.length) {
    c.window.localStorage.setItem('captureSetupSalt', 'salt');
    installMicrophone(c.window, mic);
  }
  c.M.application.listSessions = async () => ({
    items: Object.entries(sessions).map(([id, input]) => ({
      id,
      timestamp: '2026-10-01T10:00:00Z',
      ...(input !== undefined && {
        audio_info: { sample_rate: 48000, setup_fingerprint: input && tagOf(input) },
      }),
    })),
    next_cursor: null,
  });
  const { items } = c.bodies.exercises;
  items.find((item) => item.id === 'resonance-target').sequences =
    starter('resonance-target').sequences;
  items.push(starter('resonance-contrast'));
  c.M.application.listPracticeRecords = async () => ({ items: records });
  await c.activate();
  await c.pick('resonance-target');
  // The resonance gauge alone in the ring block, as the gauge picker saves it.
  c.bodies.preferences.layout = {
    practice: [{ id: 'ring', type: 'ring', fields: ['formant_dispersion'] }],
  };
  await c.M.prefs.patch({ layout: c.bodies.preferences.layout });
  await drain();
  const doc = c.window.document;
  const button = (name) =>
    [...doc.querySelectorAll('.va-vowel-chains button')].find((node) => node.textContent === name);
  const vowel = doc.querySelector('.va-vowel-chains select');
  // The Vowel select, chosen the way a person does: the value changes, then the select says so.
  const pick = async (value) => {
    vowel.value = value;
    vowel.dispatchEvent(new c.window.Event('change'));
    await drain();
  };
  const prompt = doc.querySelector('[data-block="chain_prompt"]');
  return {
    c,
    mic,
    doc,
    button,
    vowel,
    pick,
    prompt,
    text: () =>
      [
        prompt.querySelector('.va-chain-prompt__counter'),
        prompt.querySelector('.va-chain-prompt__text'),
      ].map((node) => node.textContent),
  };
}

export const savedTake = (id, hz, timestamp, more = {}) => ({
  id,
  median_dispersion_hz: hz,
  timestamp,
  dispersion_estimator: catalog.live_resonance_estimator,
  exercise_id: 'resonance-target',
  duration_seconds: 10,
  chain_vowel: null,
  chain_index: null,
  chain_step: null,
  ...more,
});

export const DESK = '5c1d2e3f-0000-4000-8000-0000000000de';
export const ee = { chain_vowel: 'ee', chain_index: 1, chain_step: 1 };
export const deskTake = savedTake(DESK, 1100, '2026-10-01T10:00:00Z', {
  ...ee,
  session_id: 'job-desk',
});
export const input = (deviceId, groupId = '', label = deviceId) => ({
  kind: 'audioinput',
  deviceId,
  groupId,
  label,
});

// Take settings open on "ee", step 1, with the snapshot's controls.
export async function snapshot(t, records, options) {
  const at = await setup(t, records, options);
  const { c, doc, mic, pick } = at;
  await pick('ee');
  await openTakeSettings(c.window, c.click);
  const control = (name) =>
    [...doc.querySelectorAll('.va-snapshot button')].find((node) => node.textContent === name);
  return {
    ...at,
    control,
    caption: () => doc.querySelector('.va-snapshot__caption').textContent,
    pinLocked: () => control('Pin matching take').getAttribute('aria-disabled') === 'true',
    use: async (id) => {
      const microphone = doc.querySelector('.va-mic select');
      microphone.value = id;
      microphone.dispatchEvent(new c.window.Event('change'));
      await drain();
    },
    // The browser lists `devices` from now on; gives the number of inputs opened by that.
    list: async (devices) => {
      const before = mic.tracks.length;
      mic.devices = devices;
      mic.changed();
      await drain();
      return mic.tracks.length - before;
    },
    finishAnalysis: async (id) => {
      let finish;
      c.M.application.watchJob = (_id, onEvent) => {
        finish = () => onEvent({ type: 'done' });
        return { close() {} };
      };
      c.M.uploadQueue.adopt(id, id);
      finish();
      await drain();
    },
  };
}
