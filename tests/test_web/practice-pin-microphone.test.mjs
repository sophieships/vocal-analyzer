// Pin and the microphone: the resonance reading shifts with the microphone, so a take from another
// one is not a match, and a take stores its reference only when its own input made the pinned take.
import assert from 'node:assert/strict';
import test from 'node:test';
import {
  DESK,
  deskTake,
  ee,
  input,
  savedTake,
  snapshot,
  tagOf,
} from './practice-chain-fixture.mjs';
import { drain, storedTake } from './practice-registry-fixture.mjs';
import { closeTakeSettings, openTakeSettings } from '../web_golden/practice-take-settings.mjs';
import { setHash } from '../web_golden/studio_app_harness.mjs';

test('Pin leaves a take from another microphone for exploration and follows a change of microphone', async (t) => {
  const { c, doc, control, caption, pinLocked, use } = await snapshot(
    t,
    [
      deskTake,
      savedTake('headset', 1000, '2026-10-02T10:00:00Z', { ...ee, session_id: 'job-headset' }),
    ],
    {
      inputs: ['desk', 'headset', 'phone'],
      sessions: { 'job-desk': 'desk', 'job-headset': 'headset' },
    }
  );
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
  assert.equal(pinLocked(), true);
  assert.equal(
    doc.querySelector('.va-snapshot__reason').textContent,
    'Pin needs a matching take made with this microphone, browser and site data.'
  );
  await closeTakeSettings(c.window, c.click);
  await c.click(c.hooks.ui.transportBtn);
  await c.clients.at(-1).options.onSetup(tagOf('phone'));
  const { context } = await storedTake(c.window, c.hooks.state.take.record_id);
  assert.equal(context.snapshot_source_record_id, null);
  c.clients.at(-1).cb.onStarted({});
  await drain();
  await c.stop('phone-take');
  await c.discard();

  await openTakeSettings(c.window, c.click);
  await c.click(control('Pin another take (exploration)'));
  assert.match(
    caption(),
    /^Your mark is 1000 Hz from a saved take on “ee” step 1, recorded Oct 2, 2026, with a different microphone, browser or site data\./
  );
  assert.equal(
    doc.querySelector('.lg-ref-label').textContent,
    '1000 Hz from a saved take on “ee” step 1, different setup.'
  );
  await use('headset');
  assert.equal(pinLocked(), false);
});

// Chromium on Windows can give the inputs of one sound chip a single group, so only the label names the default.
const chip = (inUse, desk, headset) => [
  input('default', 'chip', 'Default - ' + inUse),
  input('desk', 'chip', desk),
  input('headset', 'chip', headset),
];

for (const [desk, headset] of [
  ['Desk (Audio)', 'Headset (Audio)'],
  ['Microphone (Audio)', 'Rear - Microphone (Audio)'],
])
  test(`Pin tells the default “${desk}” from “${headset}” on its sound chip`, async (t) => {
    const { c, doc, control, pinLocked, use, list } = await snapshot(t, [deskTake], {
      inputs: ['desk'],
      sessions: { 'job-desk': 'desk' },
    });
    await list(chip(desk, desk, headset));
    await use('default');
    await c.click(control('Pin matching take'));
    await list(chip(headset, desk, headset));
    assert.equal(pinLocked(), true);
    assert.match(doc.querySelector('.lg-ref-label').textContent, /, different setup\.$/);
    await list(chip(desk, desk, headset));
    assert.equal(pinLocked(), false);
  });

test('Pin does not guess between two microphones of one name on one sound chip', async (t) => {
  const { doc, pinLocked, use, list } = await snapshot(t, [deskTake], {
    inputs: ['desk'],
    sessions: { 'job-desk': 'desk' },
  });
  await list(chip('Microphone', 'Microphone', 'Microphone'));
  await use('default');
  assert.equal(pinLocked(), true);
  assert.equal(
    doc.querySelector('.va-snapshot__reason').textContent,
    "Pin can't confirm that your matching take used this microphone."
  );
});

test('a tag that comes after another microphone opened does not count', async (t) => {
  const { c, pinLocked, use } = await snapshot(t, [deskTake], {
    inputs: ['phone', 'desk'],
    sessions: { 'job-desk': 'desk' },
  });
  const { subtle } = c.window.crypto;
  const { digest } = subtle;
  const waiting = [];
  subtle.digest = (...data) =>
    new Promise((resolve) => waiting.push(() => resolve(digest.apply(subtle, data))));
  await use('desk');
  await use('phone');
  const [desk, phone] = waiting;
  phone();
  await drain();
  desk();
  await drain();
  assert.equal(pinLocked(), true);
});

test('Pin prefers a newer take of this microphone that was saved while Practice was left', async (t) => {
  const saved = (id, hz, day) =>
    savedTake(id, hz, `2026-10-0${day}T10:00:00Z`, { ...ee, session_id: 'job-' + id });
  const { c, control, caption } = await snapshot(t, [deskTake], {
    inputs: ['desk'],
    sessions: { 'job-desk': 'desk', 'job-newer': 'desk', 'job-newest': 'phone' },
  });
  await closeTakeSettings(c.window, c.click);
  await setHash(c.window, 'recordings');
  c.M.application.listPracticeRecords = async () => ({
    items: [saved('newest', 1000, 3), saved('newer', 1200, 2), deskTake],
  });
  await setHash(c.window, 'practice');
  await openTakeSettings(c.window, c.click);
  await c.click(control('Pin matching take'));
  assert.match(caption(), /^Your mark is 1200 Hz from a saved take on “ee” step 1/);
});

test('Pin prefers a recovered take once its analysis finishes', async (t) => {
  const sessions = { 'job-desk': 'desk' };
  const closed = (await snapshot(t, [deskTake], { inputs: ['desk'], sessions })).c;
  await closeTakeSettings(closed.window, closed.click);
  await closed.click(closed.hooks.ui.transportBtn);
  await closed.clients.at(-1).options.onSetup(tagOf('desk'));
  closed.clients.at(-1).cb.onStarted({});
  await closed.stop('job-recovered');

  // The page closed before Save, and the browser opens it again.
  const { c, doc, control, caption } = await snapshot(t, [deskTake], {
    inputs: ['desk'],
    sessions,
    storage: closed.window.indexedDB,
  });
  let finish = () => {};
  Object.assign(c.M.application, {
    listActiveJobs: async () => ({
      items: c.submits.map((id) => ({ id, name: 'Resonance target' })),
    }),
    watchJob: (id, onEvent) => {
      finish = () => onEvent({ type: 'done' });
      return { close() {} };
    },
    createPracticeRecord: async (body) => ({
      ...body,
      id: body.record_id,
      session_id: 'job-recovered',
    }),
  });
  await closeTakeSettings(c.window, c.click);
  const offer = doc.querySelector('[aria-label="Unsaved recordings"]');
  await c.click(
    [...offer.querySelectorAll('button')].find((b) => b.textContent === 'Save and analyze')
  );
  assert.match(offer.textContent, /The take was saved/);

  await setHash(c.window, 'recordings');
  c.M.application.listPracticeRecords = async () => ({
    items: [
      savedTake('recovered', 1200, '2026-10-02T10:00:00Z', { ...ee, session_id: 'job-recovered' }),
      deskTake,
    ],
  });
  await setHash(c.window, 'practice');
  await openTakeSettings(c.window, c.click);
  await c.click(control('Pin matching take'));
  assert.match(caption(), /^Your mark is 1100 Hz/);

  // The analysis ends, and the saved takes now name its microphone.
  sessions['job-recovered'] = 'desk';
  c.submits.length = 0;
  finish();
  await drain();
  await c.click(control('Pin matching take'));
  assert.match(caption(), /^Your mark is 1200 Hz from a saved take on “ee” step 1/);
});

test('Pin can use a take whose analysis ends while Practice reads the saved takes', async (t) => {
  const sessions = {};
  const { c, pinLocked } = await snapshot(t, [], { inputs: ['desk'], sessions });
  await closeTakeSettings(c.window, c.click);
  await setHash(c.window, 'recordings');
  c.M.application.listPracticeRecords = async () => ({ items: [deskTake] });
  c.M.application.listActiveJobs = async () => {
    sessions['job-desk'] = 'desk';
    return { items: [] };
  };
  await setHash(c.window, 'practice');
  await openTakeSettings(c.window, c.click);
  assert.equal(pinLocked(), false);
});

test('a re-analysis that runs while Practice opens stays a re-analysis', async (t) => {
  const { c } = await snapshot(t, [], { inputs: ['desk'] });
  await setHash(c.window, 'recordings');
  c.M.uploadQueue.adopt('job-desk', 'Warm-up', { row: false });
  c.M.application.listPracticeRecords = async () => ({ items: [deskTake] });
  c.M.application.listActiveJobs = async () => ({ items: [{ id: 'job-desk', name: 'Warm-up' }] });
  await setHash(c.window, 'practice');
  assert.equal(c.M.uploadQueue.isAdopted('job-desk'), false);
});

for (const [opened, tag, expected] of [
  ['the microphone of the pinned take', tagOf('desk'), DESK],
  ['another microphone', tagOf('phone'), null],
  ['a microphone it cannot name', null, null],
]) {
  test(`a take that opens ${opened} stores ${expected ? 'the pin' : 'no reference'}`, async (t) => {
    const { c, doc, control } = await snapshot(t, [deskTake], {
      inputs: ['desk'],
      sessions: { 'job-desk': 'desk' },
    });
    await c.click(control('Pin matching take'));
    await closeTakeSettings(c.window, c.click);
    await c.click(c.hooks.ui.transportBtn);
    const client = c.clients.at(-1);
    assert.equal(client.storedAtStart.context.snapshot_source_record_id, DESK);

    await client.options.onSetup(tag);
    const { record_id } = c.hooks.state.take;
    const stored = await storedTake(c.window, record_id);
    assert.equal(stored.context.snapshot_source_record_id, expected);
    const mark = doc.querySelector('.lg-ref-label').textContent;
    assert.equal(/setup/.test(mark), expected === null, mark);
    client.cb.onStarted({});
    await drain();
    await c.stop('held');
    await c.click(c.hooks.ui.saveBtn);
    assert.equal(c.creates[0].context.snapshot_source_record_id, expected);
  });
}

test('a microphone that no longer opens locks Pin', async (t) => {
  const { c, mic, pinLocked } = await snapshot(t, [deskTake], {
    inputs: ['desk'],
    sessions: { 'job-desk': 'desk' },
  });
  await closeTakeSettings(c.window, c.click);
  await setHash(c.window, 'recordings');
  mic.refuse = 'NotReadableError';
  await setHash(c.window, 'practice');
  await openTakeSettings(c.window, c.click);
  assert.equal(pinLocked(), true);
});

test('a microphone whose tag cannot be read locks Pin', async (t) => {
  const { c, pinLocked } = await snapshot(t, [deskTake], {
    inputs: ['desk'],
    sessions: { 'job-desk': 'desk' },
  });
  await closeTakeSettings(c.window, c.click);
  await setHash(c.window, 'recordings');
  c.window.crypto.subtle.digest = async () => {
    throw new Error('The digest failed');
  };
  await setHash(c.window, 'practice');
  await openTakeSettings(c.window, c.click);
  assert.equal(pinLocked(), true);
});

test('Pin waits until the input that opened after a take is identified', async (t) => {
  const { c, mic, pinLocked, list } = await snapshot(t, [deskTake], {
    inputs: ['desk', 'phone'],
    sessions: { 'job-desk': 'desk' },
  });
  const [, phone] = mic.devices;
  const { subtle } = c.window.crypto;
  const digest = subtle.digest;
  await closeTakeSettings(c.window, c.click);
  await c.click(c.hooks.ui.transportBtn);
  await c.clients.at(-1).options.onSetup(tagOf('desk'));
  c.clients.at(-1).cb.onStarted({});
  await drain();
  await list([phone]);
  await c.stop('held');
  let identify;
  const identified = new Promise((resolve) => {
    identify = resolve;
  });
  subtle.digest = async (...input) => {
    await identified;
    return digest.apply(subtle, input);
  };
  await c.discard();
  await openTakeSettings(c.window, c.click);
  assert.equal(mic.tracks.at(-1).stopped, false);
  assert.equal(pinLocked(), true);
  identify();
  await drain();
  assert.equal(pinLocked(), true);
});

test('Pin waits until the input that opened on the return to Practice is identified', async (t) => {
  const { c, mic, pinLocked } = await snapshot(t, [deskTake], {
    inputs: ['desk'],
    sessions: { 'job-desk': 'desk' },
  });
  await closeTakeSettings(c.window, c.click);
  await setHash(c.window, 'recordings');
  mic.holds = [];
  await setHash(c.window, 'practice');
  await openTakeSettings(c.window, c.click);
  assert.equal(pinLocked(), true);
  mic.holds.forEach((hold) => hold.resolve());
  await drain();
  assert.equal(pinLocked(), false);
});

test('a take started before the idle input is identified stores the pin of its own input', async (t) => {
  const { c, mic, control } = await snapshot(t, [deskTake], {
    inputs: ['desk'],
    sessions: { 'job-desk': 'desk' },
  });
  await c.click(control('Pin matching take'));
  await closeTakeSettings(c.window, c.click);
  await setHash(c.window, 'recordings');
  mic.holds = [];
  await setHash(c.window, 'practice');
  await c.click(c.hooks.ui.transportBtn);
  await c.clients.at(-1).options.onSetup(tagOf('desk'));
  const stored = await storedTake(c.window, c.hooks.state.take.record_id);
  assert.equal(stored.context.snapshot_source_record_id, DESK);
});

test('while a take starts, Pin waits for its input, and the pin chosen at Start stays its reference', async (t) => {
  const { c, control, pinLocked } = await snapshot(t, [deskTake], {
    inputs: ['desk'],
    sessions: { 'job-desk': 'desk' },
  });
  await c.click(control('Pin matching take'));
  await closeTakeSettings(c.window, c.click);
  await c.click(c.hooks.ui.transportBtn);
  await openTakeSettings(c.window, c.click);
  assert.equal(pinLocked(), true);
  await c.click(control('Clear'));
  await c.clients.at(-1).options.onSetup(tagOf('desk'));
  const stored = await storedTake(c.window, c.hooks.state.take.record_id);
  assert.equal(stored.context.snapshot_source_record_id, DESK);
  assert.equal(pinLocked(), false);
});

test('Pin waits for the input of a take when the level opened during the browser prompt', async (t) => {
  const { c, mic, pinLocked } = await snapshot(t, [deskTake], {
    inputs: ['desk'],
    sessions: { 'job-desk': 'desk' },
  });
  await closeTakeSettings(c.window, c.click);
  mic.permission = 'prompt';
  mic.tracks.at(-1).onended();
  await drain();
  mic.holds = [];
  await c.click(c.hooks.ui.transportBtn);
  mic.permission = 'granted';
  mic.changed();
  await drain();
  const [prompt, level] = mic.holds;
  level.resolve();
  await drain();
  prompt.resolve();
  await drain();
  assert.equal(c.clients.length, 1);
  await openTakeSettings(c.window, c.click);
  assert.equal(pinLocked(), true);
  await c.clients[0].options.onSetup(tagOf('desk'));
  assert.equal(pinLocked(), false);
});

for (const [opened, tag, label] of [
  ['that microphone', tagOf('desk'), '1100 Hz from a saved take on “ee” step 1.'],
  [
    'another microphone',
    tagOf('phone'),
    '1100 Hz from a saved take on “ee” step 1, different setup.',
  ],
]) {
  test(`a new default input during a take on ${opened} leaves the mark's label alone`, async (t) => {
    const { c, mic, doc, control, use, list } = await snapshot(t, [deskTake], {
      inputs: ['default', 'desk'],
      sessions: { 'job-desk': 'desk' },
    });
    await use('desk');
    await c.click(control('Pin matching take'));
    await closeTakeSettings(c.window, c.click);
    await c.click(c.hooks.ui.transportBtn);
    await c.clients.at(-1).options.onSetup(tag);
    c.clients.at(-1).cb.onStarted({});
    await drain();
    const mark = () => doc.querySelector('.lg-ref-label').textContent;
    assert.equal(mark(), label);
    await list([input('default', 'headset'), mic.devices[1]]);
    assert.equal(mark(), label);
  });
}

test('the mark says so when the recording of the pinned take was deleted', async (t) => {
  const { c, control, caption, pinLocked } = await snapshot(t, [deskTake], {
    inputs: ['desk'],
    sessions: { 'job-desk': 'desk' },
  });
  await c.click(control('Pin matching take'));
  await closeTakeSettings(c.window, c.click);
  await setHash(c.window, 'recordings');
  // The records come after the level has said which microphone it opened.
  let load;
  c.M.application.listPracticeRecords = () => new Promise((resolve) => (load = resolve));
  await setHash(c.window, 'practice');
  load({ items: [{ ...deskTake, session_id: null }] });
  await drain();
  await openTakeSettings(c.window, c.click);
  assert.match(caption(), /a saved take without audio on “ee” step 1, .*, microphone not known\./);
  assert.equal(pinLocked(), true);
});

// A re-analysis replaces a take's session in the list, but the loaded records still name the old one.
test('Pin keeps a tag it has read when a later list lacks that analysis or its details', async (t) => {
  const sessions = { 'job-desk': 'desk' };
  const { c, control, caption, finishAnalysis } = await snapshot(
    t,
    [
      deskTake,
      savedTake('late', 1000, '2026-10-02T10:00:00Z', { ...ee, session_id: 'job-late' }),
      savedTake('later', 900, '2026-10-03T10:00:00Z', { ...ee, session_id: 'job-later' }),
    ],
    { inputs: ['desk'], sessions }
  );
  delete sessions['job-desk'];
  sessions['job-late'] = 'phone';
  await finishAnalysis('job-late');
  await c.click(control('Pin matching take'));
  assert.match(caption(), /^Your mark is 1100 Hz /);

  sessions['job-desk'] = undefined;
  sessions['job-later'] = 'phone';
  await finishAnalysis('job-later');
  assert.match(caption(), /^Your mark is 1100 Hz [^,]+, recorded Oct 1, 2026\. /);
});

test('Pin can use a take once its analysis finishes and its details can be read', async (t) => {
  const sessions = { 'job-desk': 'desk' };
  const { c, control, caption, finishAnalysis } = await snapshot(
    t,
    [deskTake, savedTake('late', 1000, '2026-10-02T10:00:00Z', { ...ee, session_id: 'job-late' })],
    { inputs: ['desk'], sessions }
  );
  sessions['job-late'] = undefined;
  await finishAnalysis('job-late');
  await c.click(control('Pin matching take'));
  assert.match(caption(), /^Your mark is 1100 Hz /);

  sessions['job-late'] = 'desk';
  await finishAnalysis('job-late');
  await c.click(control('Pin matching take'));
  assert.match(caption(), /^Your mark is 1000 Hz /);
});
