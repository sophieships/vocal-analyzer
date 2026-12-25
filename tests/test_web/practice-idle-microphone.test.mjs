// The idle level and the browser's inputs: which one it opens, when it lets go, and when it may ask
// for the microphone. Pin compares takes with the input the level has open.
import assert from 'node:assert/strict';
import test from 'node:test';
import { deskTake, input, snapshot } from './practice-chain-fixture.mjs';
import { drain } from './practice-registry-fixture.mjs';
import { closeTakeSettings, openTakeSettings } from '../web_golden/practice-take-settings.mjs';
import { setHash } from '../web_golden/studio_app_harness.mjs';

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

  // The desk microphone is unplugged, then the system default, which the level does not use, moves.
  assert.equal(await list([phone]), 1);
  assert.equal(mic.tracks.at(-2).stopped, true);
  assert.equal(pinLocked(), true);
  assert.equal(await list([input('default', 'phone'), phone]), 0);
  assert.equal(await list([input('default', 'headset'), phone]), 0);
  assert.equal(mic.tracks.at(-1).stopped, false);
});

// Chromium can open the system default although another input was asked for.
test('the level reopens when the default it opened in place of the choice moves', async (t) => {
  const { mic, use, list } = await snapshot(t, [], { inputs: ['default', 'desk', 'phone'] });
  const [, desk, phone] = mic.devices;
  mic.opens = 'default';
  await use('desk');
  assert.equal(await list([input('default', 'headset'), desk, phone]), 1);
  assert.equal(await list([input('default', 'headset'), desk, phone]), 0);
});

test('with nothing chosen, the system default is in use', async (t) => {
  const { doc } = await snapshot(t, [], { inputs: ['desk', 'default'] });
  assert.equal(doc.querySelector('.va-mic select').value, 'default');
});

test('the level reopens when the chosen default moves, by whatever name the browser opened it', async (t) => {
  const { mic, use, list } = await snapshot(t, [], { inputs: ['desk', 'default'] });
  mic.opens = 'desk';
  await use('default');
  assert.equal(await list([mic.devices[0], input('default', 'headset')]), 1);
});

test('where the permission may not cover another input, a new system default leaves the chosen one open', async (t) => {
  const { c, mic, pinLocked, use, list } = await snapshot(t, [deskTake], {
    inputs: ['default', 'desk'],
    sessions: { 'job-desk': 'desk' },
  });
  await use('desk');
  c.window.navigator.permissions.query = async () => ({ state: 'prompt' });
  assert.equal(await list([input('default', 'headset'), mic.devices[1]]), 0);
  assert.equal(mic.tracks.at(-1).stopped, false);
  assert.equal(pinLocked(), false);
});

// Firefox allows one input at a time unless the person has it remembered, and then says `prompt`.
test('where the permission may not cover another input, an unplug opens none until the person acts', async (t) => {
  const { c, mic, pinLocked, list } = await snapshot(t, [deskTake], {
    inputs: ['phone', 'desk'],
    sessions: { 'job-desk': 'desk' },
  });
  c.window.navigator.permissions.query = async () => ({ state: 'prompt' });
  const [phone, desk] = mic.devices;
  assert.equal(await list([desk]), 0);
  assert.equal(mic.tracks.at(-1).stopped, true);
  assert.equal(pinLocked(), true);
  assert.equal(await list([]), 0);
  assert.equal(await list([phone, desk]), 0);

  await closeTakeSettings(c.window, c.click);
  await setHash(c.window, 'recordings');
  await setHash(c.window, 'practice');
  await openTakeSettings(c.window, c.click);
  assert.equal(mic.tracks.at(-1).stopped, false);

  await list([]);
  await setHash(c.window, 'recordings');
  await setHash(c.window, 'practice');
  assert.equal(await list([phone, desk]), 0);
});

test('an answer about the permission does not reopen an input that failed meanwhile', async (t) => {
  const { c, mic, use, list } = await snapshot(t, [], { inputs: ['desk', 'phone', 'headset'] });
  const [, phone, headset] = mic.devices;
  let answer;
  c.window.navigator.permissions.query = () => new Promise((resolve) => (answer = resolve));
  assert.equal(await list([phone, headset]), 0);
  mic.refuse = 'NotReadableError';
  await use('headset');
  const asked = mic.requests.length;
  mic.refuse = null;
  answer({ state: 'granted' });
  await drain();
  assert.equal(mic.requests.length, asked);
  assert.equal(mic.tracks.at(-1).stopped, true);
});

test('the first capture names the inputs, and the level runs after it', async (t) => {
  const { c, mic, list } = await snapshot(t, [], {
    inputs: ['desk'],
    permission: 'prompt',
  });
  c.window.navigator.permissions.query = async () => ({ state: 'prompt' });
  assert.equal(mic.tracks.length, 0);
  await closeTakeSettings(c.window, c.click);
  await c.start();
  await list(mic.devices);
  await c.stop('held');
  await c.discard();
  assert.equal(mic.tracks.at(-1).stopped, false);
});

test('the first names move a level that opened without them to the chosen input', async (t) => {
  const { c, mic, doc, list } = await snapshot(t, [], {
    inputs: ['desk', 'phone'],
    permission: 'prompt',
  });
  c.window.localStorage.setItem('va.practice.microphone', 'phone');
  const named = mic.devices;
  const unnamed = named.map((device) => ({ ...device, deviceId: '', label: '' }));
  const heard = () =>
    mic.tracks
      .filter((track) => !track.stopped)
      .map((track) => mic.requests[track.request].audio.deviceId?.ideal);
  mic.devices = unnamed;
  await closeTakeSettings(c.window, c.click);
  await c.start();
  await c.stop('held');
  await c.discard();
  assert.deepEqual(heard(), [undefined]);
  assert.equal(await list(unnamed), 0);
  assert.equal(await list(named), 1);
  await openTakeSettings(c.window, c.click);
  assert.equal(doc.querySelector('.va-mic select').value, 'phone');
  assert.deepEqual(heard(), ['phone']);
  assert.equal(await list(named), 0);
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

test('a choice of input opens a level that dropped out, and so does a return once the permission is back', async (t) => {
  const { c, mic, pinLocked, use } = await snapshot(t, [deskTake], {
    inputs: ['desk', 'phone'],
    sessions: { 'job-desk': 'desk' },
  });
  mic.tracks.at(-1).onended();
  await drain();
  assert.equal(mic.tracks.at(-1).stopped, true);
  await use('phone');
  assert.equal(mic.requests.at(-1).audio.deviceId.ideal, 'phone');
  assert.equal(mic.tracks.at(-1).stopped, false);

  await use('desk');
  mic.permission = 'prompt';
  mic.tracks.at(-1).onended();
  await drain();
  mic.permission = 'granted';
  assert.equal(pinLocked(), true);
  await closeTakeSettings(c.window, c.click);
  await setHash(c.window, 'recordings');
  await setHash(c.window, 'practice');
  await openTakeSettings(c.window, c.click);
  assert.equal(pinLocked(), false);
});

// What the browser does while its permission is gone, after the input ended or while it is still open.
for (const [name, ended, change] of [
  ['its inputs lose their names', true, async ({ list, desk }) => list([desk])],
  ['the input is unplugged', false, async ({ list }) => list([])],
  ['the input is unplugged and another one connected', true, replaceInput],
  ['its list of inputs is slow', false, async ({ stall }) => stall()],
]) {
  test(`after a permission ran out, no microphone is asked for when ${name}`, async (t) => {
    const at = await snapshot(t, [deskTake], {
      inputs: ['desk'],
      sessions: { 'job-desk': 'desk' },
    });
    const { c, mic } = at;
    const { mediaDevices } = c.window.navigator;
    const [desk] = mic.devices;
    const stall = () => {
      mediaDevices.enumerateDevices = () => new Promise(() => {});
      mic.tracks.at(-1).onended();
    };
    if (ended) mic.tracks.at(-1).onended();
    await drain();
    const asked = mic.requests.length;
    mic.permission = 'prompt';
    await change({ ...at, desk, stall });
    await closeTakeSettings(c.window, c.click);
    await setHash(c.window, 'recordings');
    await setHash(c.window, 'practice');
    assert.equal(mic.requests.length, asked);
    assert.equal(mic.tracks.at(-1).stopped, true);
  });
}

async function replaceInput({ list, desk }) {
  await list([desk]);
  await list([]);
  await list([input('phone')]);
}

test('a take that was refused the microphone does not ask for it again', async (t) => {
  const { c, mic, doc } = await snapshot(t, [deskTake], {
    inputs: ['desk'],
    sessions: { 'job-desk': 'desk' },
  });
  await closeTakeSettings(c.window, c.click);
  const asked = mic.requests.length;
  // The browser listed the input by name just before it took the permission back.
  const { mediaDevices } = c.window.navigator;
  const { enumerateDevices } = mediaDevices;
  let answer;
  mediaDevices.enumerateDevices = () => new Promise((resolve) => (answer = resolve));
  mic.changed();
  mediaDevices.enumerateDevices = enumerateDevices;
  const { create } = c.M.realtimeClient;
  c.M.realtimeClient.create = (callbacks) =>
    Object.assign(create(callbacks), {
      start: async () => {
        mic.permission = 'prompt';
        throw new c.M.MicrophoneError('denied', 'Microphone permission was denied.');
      },
    });
  await c.click(c.hooks.ui.transportBtn);
  await drain();
  answer(mic.devices);
  await drain();
  assert.match(
    doc.querySelector('.va-mic-recovery').textContent,
    /^Your browser blocked the microphone/
  );
  assert.equal(mic.requests.length, asked);
  assert.equal(mic.tracks.at(-1).stopped, true);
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

// Every open and every close can fire `devicechange`, so an input that ends at once would reopen forever.
test('a microphone that dropped out stays off until its input changes or the person comes back', async (t) => {
  const { c, mic, doc, pinLocked, list, use } = await snapshot(t, [deskTake], {
    inputs: ['desk', 'phone'],
    sessions: { 'job-desk': 'desk' },
  });
  const [desk, phone] = mic.devices;
  const end = async () => {
    mic.tracks.at(-1).onended();
    await drain();
  };
  const opened = mic.tracks.length;
  await end();
  assert.equal(await list([desk, phone]), 0);
  assert.equal(await list([phone, desk]), 0);
  assert.equal(mic.tracks.length, opened);
  assert.equal(doc.querySelector('.va-mic__level').hidden, true);
  assert.equal(pinLocked(), true);

  assert.equal(await list([phone]), 1);
  await end();
  assert.equal(await list([phone, desk]), 0);
  await use('desk');
  assert.equal(pinLocked(), false);

  await end();
  await closeTakeSettings(c.window, c.click);
  await setHash(c.window, 'recordings');
  await setHash(c.window, 'practice');
  await openTakeSettings(c.window, c.click);
  assert.equal(pinLocked(), false);

  await end();
  for (const state of ['hidden', 'visible']) {
    Object.defineProperty(doc, 'visibilityState', { configurable: true, get: () => state });
    doc.dispatchEvent(new c.window.Event('visibilitychange'));
    await drain();
  }
  assert.equal(pinLocked(), false);

  await end();
  await closeTakeSettings(c.window, c.click);
  await c.start();
  await c.stop('held');
  await c.discard();
  await openTakeSettings(c.window, c.click);
  assert.equal(pinLocked(), false);
});

// Safari lists inputs without names until the page captures, whatever its Permissions API says.
test('after an input ended while names are hidden, a take brings the level back', async (t) => {
  const { c, mic, pinLocked } = await snapshot(t, [deskTake], {
    inputs: ['desk'],
    sessions: { 'job-desk': 'desk' },
  });
  const unnamed = mic.devices.map((device) => ({ ...device, deviceId: '', label: '' }));
  c.window.navigator.mediaDevices.enumerateDevices = async () => unnamed;
  mic.tracks.at(-1).onended();
  await drain();
  assert.equal(pinLocked(), true);
  await closeTakeSettings(c.window, c.click);
  await c.start();
  await c.stop('held');
  await c.discard();
  await openTakeSettings(c.window, c.click);
  assert.equal(mic.tracks.at(-1).stopped, false);
  assert.equal(pinLocked(), false);
});

test('a microphone that will not open is tried once, and again after another input is listed', async (t) => {
  const { c, mic, pinLocked, list } = await snapshot(t, [deskTake], {
    inputs: ['desk'],
    sessions: { 'job-desk': 'desk' },
  });
  const [desk] = mic.devices;
  mic.refuse = 'NotFoundError';
  await list([]);
  mic.refuse = 'NotReadableError';
  const asked = mic.requests.length;
  await list([desk]);
  assert.equal(mic.requests.length, asked + 1);
  await list([desk]);
  await closeTakeSettings(c.window, c.click);
  await c.pick('pitch-glide');
  await c.pick('resonance-target');
  assert.equal(mic.requests.length, asked + 1);

  await openTakeSettings(c.window, c.click);
  await list([]);
  mic.refuse = null;
  assert.equal(await list([desk]), 1);
  assert.equal(pinLocked(), false);
});

test('a device list that fails after a newer one came back leaves the microphone named', async (t) => {
  const { c, mic, doc } = await snapshot(t, [deskTake], {
    inputs: ['desk'],
    sessions: { 'job-desk': 'desk' },
  });
  const { mediaDevices } = c.window.navigator;
  const answers = [];
  mediaDevices.enumerateDevices = () =>
    new Promise((resolve, reject) => answers.push({ resolve, reject }));
  mic.changed();
  mic.changed();
  const [early, late] = answers;
  late.resolve(mic.devices);
  await drain();
  early.reject(new Error('The list failed'));
  await drain();
  assert.equal(doc.querySelector('.va-transport__device').textContent, 'desk');
});

test('a device list that comes back after a newer one does not ask for the microphone', async (t) => {
  const { c, mic, doc } = await snapshot(t, [deskTake], {
    inputs: ['desk'],
    sessions: { 'job-desk': 'desk' },
  });
  const { mediaDevices } = c.window.navigator;
  const named = mic.devices;
  const answers = [];
  mediaDevices.enumerateDevices = () => new Promise((resolve) => answers.push(resolve));
  mic.changed();
  mic.permission = 'prompt';
  mic.tracks.at(-1).onended();
  const asked = mic.requests.length;
  const unnamed = named.map((device) => ({ ...device, deviceId: '', label: '' }));
  const [early, ...late] = answers;
  late.forEach((answer) => answer(unnamed));
  await drain();
  early(named);
  await drain();
  await closeTakeSettings(c.window, c.click);
  await setHash(c.window, 'recordings');
  await setHash(c.window, 'practice');
  answers.at(-1)(unnamed);
  await drain();
  await openTakeSettings(c.window, c.click);
  assert.equal(mic.requests.length, asked);
  assert.equal(doc.querySelector('.va-mic__level').hidden, true);
});

test('an input that ends or fails to open after another replaced it leaves the level and Pin alone', async (t) => {
  const { mic, doc, pinLocked, use } = await snapshot(t, [deskTake], {
    inputs: ['desk', 'phone'],
    sessions: { 'job-desk': 'desk' },
  });
  const [replaced] = mic.tracks;
  mic.holds = [];
  await use('phone');
  await use('desk');
  const [phone, desk] = mic.holds;
  desk.resolve();
  await drain();
  assert.equal(pinLocked(), false);
  replaced.onended();
  await drain();
  assert.equal(pinLocked(), false);
  mic.refuse = 'NotReadableError';
  phone.resolve();
  await drain();
  assert.equal(doc.querySelector('.va-mic__level').hidden, false);
  assert.equal(pinLocked(), false);
});
