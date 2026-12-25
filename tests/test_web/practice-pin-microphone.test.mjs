// Pin and the microphone: the resonance reading shifts with the microphone, so a take from another
// one is not a match, and a take stores its reference only when its own input made the pinned take.
import assert from 'node:assert/strict';
import test from 'node:test';
import { savedTake, setup, tagOf } from './practice-chain-fixture.mjs';
import { drain, storedTake } from './practice-registry-fixture.mjs';
import { closeTakeSettings, openTakeSettings } from '../web_golden/practice-take-settings.mjs';
import { setHash } from '../web_golden/studio_app_harness.mjs';

const DESK = '5c1d2e3f-0000-4000-8000-0000000000de';
const ee = { chain_vowel: 'ee', chain_index: 1, chain_step: 1 };
const deskTake = savedTake(DESK, 1100, '2026-10-01T10:00:00Z', { ...ee, session_id: 'job-desk' });
const input = (deviceId, groupId) => ({ kind: 'audioinput', deviceId, groupId, label: deviceId });

// Take settings open on "ee", step 1, with the snapshot's controls.
async function snapshot(t, records, options) {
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
  assert.equal(pinLocked(), false);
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
    assert.equal(/microphone/.test(mark), expected === null, mark);
    client.cb.onStarted({});
    await drain();
    await c.stop('held');
    await c.click(c.hooks.ui.saveBtn);
    assert.equal(c.creates[0].context.snapshot_source_record_id, expected);
  });
}

// Opening an input can itself fire `devicechange`, so an event alone must not reopen it.
test('the idle level reopens only when an input it uses is another one', async (t) => {
  const { mic, pinLocked, list } = await snapshot(t, [deskTake], {
    inputs: ['desk', 'phone'],
    sessions: { 'job-desk': 'desk' },
  });
  const [desk, phone] = mic.devices;
  assert.equal(await list([desk, phone]), 0);
  assert.equal(await list([phone, desk]), 0);
  assert.equal(await list([desk, phone, input('headset')]), 0);
  assert.equal(mic.tracks.at(-1).stopped, false);
  assert.equal(pinLocked(), false);

  // The desk microphone is unplugged, then the system default moves to another device.
  assert.equal(await list([phone]), 1);
  assert.equal(mic.tracks.at(-2).stopped, true);
  assert.equal(pinLocked(), true);
  assert.equal(await list([input('default', 'phone'), phone]), 1);
  assert.equal(await list([input('default', 'headset'), phone]), 1);
});

test('unplugging the only microphone locks Pin, and plugging it in again opens it anew', async (t) => {
  const { mic, pinLocked, list } = await snapshot(t, [deskTake], {
    inputs: ['desk'],
    sessions: { 'job-desk': 'desk' },
  });
  const [desk] = mic.devices;
  const unplugged = mic.tracks.at(-1);
  assert.equal(pinLocked(), false);
  mic.refuse = 'NotFoundError';
  await list([]);
  assert.equal(unplugged.stopped, true);
  assert.equal(pinLocked(), true);

  mic.refuse = null;
  assert.equal(await list([desk]), 1);
  assert.equal(mic.tracks.at(-1).stopped, false);
  assert.equal(pinLocked(), false);
});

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

test('an input that opens after the page was left is let go', async (t) => {
  const { c, mic } = await snapshot(t, [deskTake], {
    inputs: ['desk'],
    sessions: { 'job-desk': 'desk' },
  });
  await closeTakeSettings(c.window, c.click);
  await setHash(c.window, 'recordings');
  mic.holds = [];
  await setHash(c.window, 'practice');
  await setHash(c.window, 'recordings');
  mic.holds[0].resolve();
  await drain();
  assert.equal(mic.tracks.at(-1).stopped, true);
});

// A browser lists inputs without their names once its permission has run out.
test('a list without names keeps the chosen microphone', async (t) => {
  const { mic, doc, pinLocked, use, list } = await snapshot(t, [deskTake], {
    inputs: ['builtin', 'desk'],
    sessions: { 'job-desk': 'desk' },
  });
  assert.equal(pinLocked(), true);
  const { devices } = mic;
  const asked = mic.requests.length;
  mic.holds = [];
  mic.permission = 'prompt';
  await use('desk');
  await list(devices);
  mic.holds.forEach((hold) => hold.resolve());
  await drain();
  await list(devices);
  assert.equal(mic.requests.length, asked + 1);
  assert.equal(doc.querySelector('.va-mic select').value, 'desk');
  assert.equal(mic.tracks.at(-1).stopped, false);
  assert.equal(pinLocked(), false);
});

test('a microphone unplugged while names were hidden gives way once one opens', async (t) => {
  const { c, mic, doc, pinLocked, list } = await snapshot(t, [deskTake], {
    inputs: ['desk', 'builtin'],
    sessions: { 'job-desk': 'desk' },
  });
  await closeTakeSettings(c.window, c.click);
  await setHash(c.window, 'recordings');
  mic.permission = 'prompt';
  await list([mic.devices[1]]);
  await setHash(c.window, 'practice');
  await openTakeSettings(c.window, c.click);
  assert.equal(doc.querySelector('.va-mic select').value, 'builtin');
  assert.equal(mic.requests.at(-1).audio.deviceId.ideal, 'builtin');
  assert.equal(pinLocked(), true);
});

test('after the browser takes the permission back, only Start asks for the microphone', async (t) => {
  const { c, mic, doc, pinLocked, list } = await snapshot(t, [deskTake], {
    inputs: ['desk'],
    sessions: { 'job-desk': 'desk' },
  });
  const { devices } = mic;
  const asked = mic.requests.length;
  mic.permission = 'prompt';
  mic.refuse = 'NotAllowedError';
  mic.tracks.at(-1).onended();
  await list(devices);
  await list(devices);
  assert.equal(mic.requests.length, asked);
  assert.equal(doc.querySelector('.va-mic__level').hidden, true);
  assert.equal(pinLocked(), true);

  mic.refuse = null;
  await closeTakeSettings(c.window, c.click);
  await c.start();
  assert.equal(mic.requests[asked].audio.deviceId.ideal, 'desk');
  assert.equal(c.clients.at(-1).options.deviceId, 'desk');
});

test('a refused prompt is not repeated by later device events', async (t) => {
  const { c, mic, list } = await snapshot(t, [deskTake], {
    inputs: ['desk'],
    sessions: { 'job-desk': 'desk' },
  });
  const { devices } = mic;
  await closeTakeSettings(c.window, c.click);
  await setHash(c.window, 'recordings');
  mic.permission = 'prompt';
  mic.refuse = 'NotAllowedError';
  const asked = mic.requests.length;
  await setHash(c.window, 'practice');
  assert.equal(mic.requests.length, asked + 1);
  await list(devices);
  await list(devices);
  assert.equal(mic.requests.length, asked + 1);
});

test('a microphone that dropped out opens again with the next device event or return to Practice', async (t) => {
  const { c, mic, pinLocked, list } = await snapshot(t, [deskTake], {
    inputs: ['desk'],
    sessions: { 'job-desk': 'desk' },
  });
  mic.tracks.at(-1).onended();
  assert.equal(pinLocked(), true);
  assert.equal(await list(mic.devices), 1);
  assert.equal(pinLocked(), false);

  mic.tracks.at(-1).onended();
  await closeTakeSettings(c.window, c.click);
  await setHash(c.window, 'recordings');
  await setHash(c.window, 'practice');
  await openTakeSettings(c.window, c.click);
  assert.equal(pinLocked(), false);
});

for (const [opened, tag, label] of [
  ['that microphone', tagOf('desk'), '1100 Hz from a saved take on “ee” step 1.'],
  [
    'another microphone',
    tagOf('phone'),
    '1100 Hz from a saved take on “ee” step 1, with a different microphone, browser or site data.',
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

test('an input that fails to open after another replaced it leaves the level and Pin alone', async (t) => {
  const { mic, doc, pinLocked, use } = await snapshot(t, [deskTake], {
    inputs: ['desk', 'phone'],
    sessions: { 'job-desk': 'desk' },
  });
  mic.holds = [];
  await use('phone');
  await use('desk');
  const [phone, desk] = mic.holds;
  desk.resolve();
  await drain();
  assert.equal(pinLocked(), false);
  mic.refuse = 'NotReadableError';
  phone.resolve();
  await drain();
  assert.equal(doc.querySelector('.va-mic__level').hidden, false);
  assert.equal(pinLocked(), false);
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
