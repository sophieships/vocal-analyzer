// Vowel chains and the live snapshot reference on Resonance target, in the booted Practice surface.
import { starterLibrary } from './browser-application-fixture.ts';
import assert from 'node:assert/strict';
import test from 'node:test';
import { readFileSync } from 'node:fs';
import { boot, drain, storedTake } from './practice-registry-fixture.mjs';
import { closeTakeSettings, openTakeSettings } from '../web_golden/practice-take-settings.mjs';

const catalog = JSON.parse(
  readFileSync(new URL('../../web/app/application/catalog.json', import.meta.url))
);
const chains = (await starterLibrary()).items.find(
  (item) => item.id === 'resonance-target'
).sequences;

async function setup(t, records = []) {
  const c = await boot(t);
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

test('Pin reads the newest take of the current vowel and step from the live estimator', async (t) => {
  const take = (id, hz, timestamp, more = {}) => ({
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
  const { c, doc, button, pick } = await setup(t, [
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
  ]);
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
    /^Your mark is 900 Hz from a saved take without audio on “oo” step 1, recorded .+, not your current task\. Measured with live_lpc_f1_f3_v1\.$/
  );
  assert.match(
    announcement(),
    /^Your mark is 900 Hz from a saved take without audio on “oo” step 1, recorded .+, not your current task\.$/
  );
  // The oo take was kept without its audio: the mark says so and draws apart from a playable one.
  assert.deepEqual(ref(), {
    line: true,
    variant: 'unavailable',
    spread: false,
    label: '900 Hz from a saved take without audio on “oo” step 1, not your current task.',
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
    });
    const { c, doc, pick } = await setup(t, [
      take('5c1d2e3f-0000-4000-8000-0000000000ee', 'ee'),
      take('5c1d2e3f-0000-4000-8000-00000000000f', 'oo'),
    ]);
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
