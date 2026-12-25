// Vowel chains and the live snapshot reference on Resonance target, in the booted Practice surface.
import { starterLibrary } from './browser-application-fixture.ts';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import test from 'node:test';
import { readFileSync } from 'node:fs';
import { boot, drain, storedTake } from './practice-registry-fixture.mjs';
import { closeTakeSettings, openTakeSettings } from '../web_golden/practice-take-settings.mjs';
import { installMicrophone } from '../web_golden/practice_microphone_fixture.mjs';

const catalog = JSON.parse(
  readFileSync(new URL('../../web/app/application/catalog.json', import.meta.url))
);
const chains = (await starterLibrary()).items.find(
  (item) => item.id === 'resonance-target'
).sequences;

// The tag a take from input `id` saves: a digest of the browser's salt and the input's id.
const tagOf = (id) =>
  createHash('sha256')
    .update(JSON.stringify(['salt', id]))
    .digest('hex')
    .slice(0, 32);

// `inputs` are the microphones this browser lists, the first in use; `sessions` maps an analysis to
// the input its take used, or to null when the analysis has no setup tag.
async function setup(t, records = [], { inputs = [], sessions = {} } = {}) {
  const c = await boot(t);
  const mic = {
    permission: 'granted',
    amplitude: 0,
    devices: inputs.map((id) => ({ kind: 'audioinput', deviceId: id, label: id })),
  };
  if (inputs.length) {
    c.window.localStorage.setItem('captureSetupSalt', 'salt');
    installMicrophone(c.window, mic);
  }
  c.M.application.listSessions = async () => ({
    items: Object.entries(sessions).map(([id, input]) => ({
      id,
      timestamp: '2026-10-01T10:00:00Z',
      audio_info: { sample_rate: 48000, setup_fingerprint: input && tagOf(input) },
    })),
    next_cursor: null,
  });
  c.bodies.exercises.items.find((item) => item.id === 'resonance-target').sequences = chains;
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

test('the chain setup is an h3 section that names the dialect and the target word', async (t) => {
  const { doc, vowel, pick, text } = await setup(t);
  const heading = doc.querySelector('.va-vowel-chains h3');
  assert.equal(heading.textContent, 'Vowel chains');
  assert.equal(doc.querySelector(`label[for="${vowel.id}"]`).textContent, 'Vowel');
  assert.deepEqual(
    [...vowel.options].map((option) => option.textContent),
    [
      'ee, as in see',
      'eh, as in bed',
      'ay, as in day',
      'ah, as in father',
      'oh, as in go',
      'oo, as in too',
    ]
  );
  await pick('ah');
  assert.deepEqual(text(), ['ah, chain 1, step 1 of 5', 'hot']);
  const notes = [...doc.querySelectorAll('.va-vowel-chains p')].map((node) => node.textContent);
  assert.deepEqual(notes, [
    'ah as in father, in General American English; no r follows the vowel, because r moves the reading',
    'Chant it on one note first, then say it naturally.',
    'Compare readings on “hot”: the sounds around it move the reading.',
  ]);
});

test('Start freezes oo, chain 2, step 4 into the take; the controls lock and Save keeps it', async (t) => {
  const { c, doc, button, vowel, pick, prompt, text } = await setup(t);
  await pick('oo');
  await c.click(button('Chain 2'));
  assert.equal(button('Chain 2').getAttribute('aria-pressed'), 'true');
  for (let i = 0; i < 3; i++) await c.click(button('More complex'));
  assert.deepEqual(text(), [
    'oo, chain 2, step 4 of 5',
    'Lou’s cool soup at noon'.replace('’', "'"),
  ]);
  await c.start();
  const supplied = c.clients.at(-1).storedAtStart.context.supplied;
  assert.deepEqual(
    [supplied.chain_vowel, supplied.chain_index, supplied.chain_step, supplied.start_segment_id],
    ['oo', 2, 4, 'oo-2-4']
  );
  assert.deepEqual(
    [...doc.querySelectorAll('.va-vowel-chains button')]
      .filter((node) => !node.disabled && node.getAttribute('aria-disabled') !== 'true')
      .map((node) => node.textContent),
    []
  );
  assert.equal(vowel.disabled, true);
  assert.equal(doc.querySelector('[aria-label="Sequence controls"]').hidden, true);
  // A selection change made around the lock leaves the running take's step alone.
  c.hooks.state.segmentCursors.set('chain-ee-1', 2);
  await pick('ee');
  assert.equal(vowel.value, 'oo');
  assert.equal(text()[0], 'oo, chain 2, step 4 of 5');
  await c.stop('chain-held');
  const recordId = c.hooks.state.take.record_id;
  await c.click(c.hooks.ui.saveBtn);
  assert.equal(c.creates.length, 1);
  assert.deepEqual(
    [
      c.creates[0].record_id,
      c.creates[0].chain_vowel,
      c.creates[0].chain_index,
      c.creates[0].chain_step,
    ],
    [recordId, 'oo', 2, 4]
  );
  assert.equal(prompt.querySelectorAll('[aria-live]').length, 1);
});

test('the step prompt sits just above the live gauges on a phone and on a desktop, never copied', async (t) => {
  const { c, doc, prompt } = await setup(t);
  assert.equal(prompt.nextElementSibling, c.hooks.ui.gaugeZone);
  c.phone.matches = true;
  c.phone.dispatchEvent(new c.window.Event('change'));
  await drain();
  assert.equal(prompt.nextElementSibling, c.hooks.ui.gaugeZone);
  assert.equal(doc.querySelectorAll('[data-block="chain_prompt"]').length, 1);
  assert.equal(doc.querySelectorAll('.va-chain-prompt__text').length, 1);
});

test('another exercise hides the chain and saves no chain fields', async (t) => {
  const { c, prompt } = await setup(t);
  await c.pick('phrase-read');
  assert.equal(prompt.hidden, true);
  await c.start();
  const supplied = c.clients.at(-1).storedAtStart.context.supplied;
  assert.deepEqual(
    [supplied.chain_vowel, supplied.chain_index, supplied.chain_step],
    [null, null, null]
  );
});

test('the chosen chain and step are still selected after another exercise and back', async (t) => {
  const { c, button, pick, text } = await setup(t);
  await pick('oo');
  await c.click(button('More complex'));
  await c.pick('phrase-read');
  await c.pick('resonance-target');
  assert.deepEqual(text(), ['oo, chain 1, step 2 of 5', 'blue moon']);
});

const savedTake = (id, hz, timestamp, more = {}) => ({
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

test('Pin reads the newest take of the current vowel and step from the live estimator', async (t) => {
  const take = savedTake;
  const { c, doc, button, pick } = await setup(
    t,
    [
      take('ee-old', 1100, '2026-10-01T10:00:00Z', {
        chain_vowel: 'ee',
        chain_index: 1,
        chain_step: 1,
        session_id: 'job-ee-old',
      }),
      take('ee-other-estimator', 700, '2026-10-20T10:00:00Z', {
        chain_vowel: 'ee',
        chain_index: 1,
        chain_step: 1,
        dispersion_estimator: 'lpc_v0',
      }),
      take('oo', 900, '2026-10-10T10:00:00Z', { chain_vowel: 'oo', chain_index: 1, chain_step: 1 }),
    ],
    { inputs: ['desk'], sessions: { 'job-ee-old': 'desk' } }
  );
  await pick('ee');
  await openTakeSettings(c.window, c.click);
  const control = (name) =>
    [...doc.querySelectorAll('.va-snapshot button')].find((node) => node.textContent === name);
  const caption = () => doc.querySelector('.va-snapshot__caption').textContent;
  const announcement = () => doc.querySelector('.va-snapshot [aria-live="polite"]').textContent;
  // The reference on the resonance gauge's value axis: its line, its label and the live spread.
  const ref = () => ({
    line: !doc.querySelector('.lg-ref').hidden,
    variant: doc.querySelector('.lg-ref').getAttribute('data-variant'),
    label: doc.querySelector('.lg-ref-label').textContent,
    spread: !doc.querySelector('.lg-ref-spread').hidden,
  });
  assert.equal(ref().line, false);
  assert.equal(control('Snapshot').getAttribute('aria-disabled'), 'true');
  await c.click(control('Pin matching take'));
  assert.match(
    caption(),
    /^Your mark is 1100 Hz from a saved take on “ee” step 1, recorded .+\. Measured with live_lpc_f1_f3_v1\.$/
  );
  assert.deepEqual(ref(), {
    line: true,
    variant: 'saved',
    spread: false,
    label: '1100 Hz from a saved take on “ee” step 1.',
  });
  await c.click(control('Pin another take (exploration)'));
  assert.match(
    caption(),
    /^Your mark is 900 Hz from a saved take without audio on “oo” step 1, recorded .+, not your current task, microphone not known\. Measured with live_lpc_f1_f3_v1\.$/
  );
  assert.match(
    announcement(),
    /^Your mark is 900 Hz from a saved take without audio on “oo” step 1, recorded .+, not your current task, microphone not known\.$/
  );
  // The oo take was kept without its audio: the mark says so and draws apart from a playable one.
  assert.deepEqual(ref(), {
    line: true,
    variant: 'unavailable',
    spread: false,
    label:
      '900 Hz from a saved take without audio on “oo” step 1, not your current task, microphone not known.',
  });
  await closeTakeSettings(c.window, c.click);
  await c.click(button('More complex'));
  await openTakeSettings(c.window, c.click);
  assert.equal(control('Pin matching take').getAttribute('aria-disabled'), 'true');
  assert.equal(
    doc.querySelector('.va-snapshot__reason').textContent,
    'Pin needs a saved take of ee, step 2.'
  );
  const clear = control('Clear');
  clear.focus();
  await c.click(clear);
  assert.equal(doc.activeElement, clear);
  assert.equal(clear.getAttribute('aria-disabled'), 'true');
  assert.equal(caption(), '');
  assert.equal(announcement(), 'Your mark was cleared.');
  assert.equal(ref().line, false);
});

for (const [pin, expected] of [
  [null, null],
  ['Pin matching take', '5c1d2e3f-0000-4000-8000-0000000000ee'],
  ['Pin another take (exploration)', null],
]) {
  test(`the take log stores ${JSON.stringify(expected)} as the snapshot record id after ${pin ?? 'no pin'}`, async (t) => {
    const take = (id, chain_vowel) => ({
      id,
      median_dispersion_hz: 1000,
      timestamp: '2026-10-01T10:00:00Z',
      dispersion_estimator: catalog.live_resonance_estimator,
      exercise_id: 'resonance-target',
      duration_seconds: 10,
      chain_vowel,
      chain_index: 1,
      chain_step: 1,
      session_id: `job-${chain_vowel}`,
    });
    const { c, doc, pick } = await setup(
      t,
      [
        take('5c1d2e3f-0000-4000-8000-0000000000ee', 'ee'),
        take('5c1d2e3f-0000-4000-8000-00000000000f', 'oo'),
      ],
      { inputs: ['desk'], sessions: { 'job-ee': 'desk', 'job-oo': 'desk' } }
    );
    await pick('ee');
    if (pin) {
      await openTakeSettings(c.window, c.click);
      await c.click(
        [...doc.querySelectorAll('.va-snapshot button')].find((node) => node.textContent === pin)
      );
      await closeTakeSettings(c.window, c.click);
    }
    await c.start();
    assert.equal(c.clients.at(-1).storedAtStart.context.snapshot_source_record_id, expected);
  });
}

// The resonance reading shifts with the microphone, so a take from another one is not a match.
test('Pin leaves a take from another microphone for exploration and follows a change of microphone', async (t) => {
  const ee = { chain_vowel: 'ee', chain_index: 1, chain_step: 1 };
  const DESK = '5c1d2e3f-0000-4000-8000-0000000000de';
  const { c, doc, pick } = await setup(
    t,
    [
      savedTake(DESK, 1100, '2026-10-01T10:00:00Z', { ...ee, session_id: 'job-desk' }),
      savedTake('headset', 1000, '2026-10-02T10:00:00Z', { ...ee, session_id: 'job-headset' }),
    ],
    {
      inputs: ['desk', 'headset', 'phone'],
      sessions: { 'job-desk': 'desk', 'job-headset': 'headset' },
    }
  );
  await pick('ee');
  await openTakeSettings(c.window, c.click);
  const control = (name) =>
    [...doc.querySelectorAll('.va-snapshot button')].find((node) => node.textContent === name);
  const caption = () => doc.querySelector('.va-snapshot__caption').textContent;
  const locked = (name) => control(name).getAttribute('aria-disabled') === 'true';
  const use = async (input) => {
    const microphone = doc.querySelector('.va-mic select');
    microphone.value = input;
    microphone.dispatchEvent(new c.window.Event('change'));
    await drain();
  };
  // The headset's take is newer, but the desk microphone is in use.
  await c.click(control('Pin matching take'));
  assert.match(
    caption(),
    /^Your mark is 1100 Hz from a saved take on “ee” step 1, recorded Oct 1, 2026\. Measured/
  );

  await use('phone');
  assert.match(
    caption(),
    /^Your mark is 1100 Hz .+, with a different microphone, browser or site data\./
  );
  assert.equal(locked('Pin matching take'), true);
  assert.equal(
    doc.querySelector('.va-snapshot__reason').textContent,
    'Pin needs a matching take made with this microphone, browser and site data.'
  );
  await closeTakeSettings(c.window, c.click);
  await c.start();
  assert.equal(c.clients.at(-1).storedAtStart.context.snapshot_source_record_id, null);
  await c.stop('phone-take');
  await c.discard();

  await openTakeSettings(c.window, c.click);
  await c.click(control('Pin another take (exploration)'));
  assert.match(
    caption(),
    /^Your mark is 1000 Hz .+, with a different microphone, browser or site data\./
  );
  await use('headset');
  assert.equal(locked('Pin matching take'), false);
});

// Opening an input can itself fire `devicechange`, so an event alone must not reopen it.
test('the idle level reopens only when an input it uses is another one', async (t) => {
  const input = (deviceId, groupId) => ({ kind: 'audioinput', deviceId, groupId, label: deviceId });
  const { c, mic, doc, pick } = await setup(
    t,
    [
      savedTake('desk', 1100, '2026-10-01T10:00:00Z', {
        chain_vowel: 'ee',
        chain_index: 1,
        chain_step: 1,
        session_id: 'job-desk',
      }),
    ],
    { inputs: ['desk', 'phone'], sessions: { 'job-desk': 'desk' } }
  );
  await pick('ee');
  await openTakeSettings(c.window, c.click);
  const pinLocked = () =>
    [...doc.querySelectorAll('.va-snapshot button')]
      .find((node) => node.textContent === 'Pin matching take')
      .getAttribute('aria-disabled') === 'true';
  const opened = mic.tracks.length;
  const change = async (devices) => {
    mic.devices = devices;
    mic.changed();
    await drain();
    return mic.tracks.length - opened;
  };
  const [desk, phone] = mic.devices;
  assert.equal(await change([desk, phone]), 0);
  assert.equal(await change([phone, desk]), 0);
  assert.equal(await change([desk, phone, input('headset')]), 0);
  assert.equal(mic.tracks.at(-1).stopped, false);
  assert.equal(pinLocked(), false);

  // The desk microphone is unplugged, then the system default moves to another device.
  assert.equal(await change([phone]), 1);
  assert.equal(mic.tracks.at(-2).stopped, true);
  assert.equal(pinLocked(), true);
  assert.equal(await change([input('default', 'phone'), phone]), 2);
  assert.equal(await change([input('default', 'headset'), phone]), 3);
});

// A re-analysis replaces a take's session in the list, but the loaded records still name the old one.
test('Pin keeps a tag it has read when a later list lacks that analysis', async (t) => {
  const ee = { chain_vowel: 'ee', chain_index: 1, chain_step: 1 };
  const sessions = { 'job-desk': 'desk' };
  const { c, doc, pick } = await setup(
    t,
    [
      savedTake('desk', 1100, '2026-10-01T10:00:00Z', { ...ee, session_id: 'job-desk' }),
      savedTake('late', 1000, '2026-10-02T10:00:00Z', { ...ee, session_id: 'job-late' }),
    ],
    { inputs: ['desk'], sessions }
  );
  await pick('ee');
  await openTakeSettings(c.window, c.click);
  const pin = [...doc.querySelectorAll('.va-snapshot button')].find(
    (node) => node.textContent === 'Pin matching take'
  );
  assert.equal(pin.getAttribute('aria-disabled'), null);
  delete sessions['job-desk'];
  sessions['job-late'] = 'phone';
  let finish;
  c.M.application.watchJob = (_id, onEvent) => {
    finish = () => onEvent({ type: 'done' });
    return { close() {} };
  };
  c.M.uploadQueue.adopt('job-late', 'late');
  finish();
  await drain();
  await c.click(pin);
  assert.match(doc.querySelector('.va-snapshot__caption').textContent, /^Your mark is 1100 Hz /);
});

test('a live snapshot keeps naming its vowel after the vowel changes; the next one replaces it', async (t) => {
  const { c, doc, pick } = await setup(t);
  const control = (name) =>
    [...doc.querySelectorAll('.va-snapshot button')].find((node) => node.textContent === name);
  const caption = () => doc.querySelector('.va-snapshot__caption').textContent;
  const sing = async (values) => {
    for (const [i, hz] of values.entries()) {
      c.clock.now += 100;
      c.clients.at(-1).cb.onPacket({
        frame: { timestamp_s: i / 10, duration_s: 0.1, voiced: true, f0_hz: 180, rms_dbfs: -20 },
        resonance: { formant_dispersion_hz: hz },
      });
    }
    await drain();
  };
  await c.start();
  await sing([1160, 1200, 1180, 1170, 1190, 1180]);
  await openTakeSettings(c.window, c.click);
  await c.click(control('Snapshot'));
  assert.equal(
    caption(),
    'Your mark is 1180 Hz from a live snapshot on “ee” step 1, pitch near 180 Hz. Measured with live_lpc_f1_f3_v1.'
  );
  assert.equal(doc.querySelector('.lg-ref-spread').hidden, false);
  // The step row repeats the gauge's value for a phone, hidden from assistive technology.
  const live = doc.querySelector('[data-block="chain_prompt"] .va-chain-prompt__live');
  assert.equal(live.textContent, 'resonance 1180 Hz');
  assert.equal(live.getAttribute('aria-hidden'), 'true');
  await closeTakeSettings(c.window, c.click);
  await c.stop('first');
  await c.discard();
  await pick('oo');
  await openTakeSettings(c.window, c.click);
  assert.equal(
    caption(),
    'Your mark is 1180 Hz from a live snapshot on “ee” step 1, pitch near 180 Hz. Measured with live_lpc_f1_f3_v1.'
  );
  await closeTakeSettings(c.window, c.click);
  await c.start();
  await sing([900, 920, 910, 905, 915, 910]);
  await openTakeSettings(c.window, c.click);
  await c.click(control('Snapshot'));
  assert.equal(
    caption(),
    'Your mark is 910 Hz from a live snapshot on “oo” step 1, pitch near 180 Hz. Measured with live_lpc_f1_f3_v1.'
  );
  assert.equal(doc.querySelectorAll('.va-snapshot__caption').length, 1);
});
