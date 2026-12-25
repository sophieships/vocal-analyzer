// The browser can list its inputs late: while the level still opens one, or after it did. The level
// keeps the input that opened unless that one, or the chosen one, is another one now.
// It can also list them without names, once its permission has run out.
import assert from 'node:assert/strict';
import test from 'node:test';
import { deskTake, input, snapshot } from './practice-chain-fixture.mjs';
import { drain } from './practice-registry-fixture.mjs';
import { closeTakeSettings, openTakeSettings } from '../web_golden/practice-take-settings.mjs';
import { setHash } from '../web_golden/studio_app_harness.mjs';

const sessions = { 'job-desk': 'desk' };
// Firefox and Safari can say `prompt` although they allow the input in use.
const saysPrompt = ({ c }) => {
  c.window.navigator.permissions.query = async () => ({ state: 'prompt' });
};
const release = async (mic) => {
  const { holds } = mic;
  mic.holds = null;
  holds.forEach((hold) => hold.resolve());
  await drain();
};

for (const [name, pending] of [
  ['after the level opened', false],
  ['while the level opens', true],
])
  test(`the first names, ${name}, keep the microphone the person allowed`, async (t) => {
    const at = await snapshot(t, [deskTake], {
      inputs: ['phone', 'desk'],
      permission: 'prompt',
      sessions,
    });
    const { c, mic, doc, pinLocked } = at;
    saysPrompt(at);
    mic.opens = 'desk';
    const { mediaDevices } = c.window.navigator;
    const read = mediaDevices.enumerateDevices;
    let list;
    const late = new Promise((resolve) => (list = resolve));
    mediaDevices.enumerateDevices = async () => {
      if (mic.permission === 'granted') await late;
      return read();
    };
    await closeTakeSettings(c.window, c.click);
    await c.start();
    await c.stop('held');
    if (pending) mic.holds = [];
    await c.discard();
    list();
    await drain();
    if (pending) await release(mic);
    await openTakeSettings(c.window, c.click);
    assert.equal(doc.querySelector('.va-mic select').value, 'desk');
    assert.equal(mic.tracks.at(-1).stopped, false);
    assert.equal(pinLocked(), false);
  });

// `desk` is opening again while another device becomes the system default.
async function reopening(t) {
  const at = await snapshot(t, [deskTake], { inputs: ['default', 'desk', 'phone'], sessions });
  const { c, mic, use, list } = at;
  await use('desk');
  await closeTakeSettings(c.window, c.click);
  await setHash(c.window, 'recordings');
  mic.holds = [];
  await setHash(c.window, 'practice');
  await list([input('default', 'headset'), ...mic.devices.slice(1)]);
  assert.equal(mic.holds.length, 1);
  return at;
}

test('a new system default while the chosen microphone opens leaves it alone', async (t) => {
  const at = await reopening(t);
  const { c, mic, pinLocked } = at;
  saysPrompt(at);
  await release(mic);
  await openTakeSettings(c.window, c.click);
  assert.equal(mic.tracks.at(-1).stopped, false);
  assert.equal(pinLocked(), false);
});

test('a new system default while the default opens in place of the choice opens the new one', async (t) => {
  const { mic } = await reopening(t);
  mic.opens = 'default';
  const asked = mic.requests.length;
  await release(mic);
  assert.equal(mic.requests.length, asked + 1);
  assert.deepEqual(
    mic.tracks.slice(-2).map((track) => track.stopped),
    [true, false]
  );
});

test('a new system default while the chosen microphone opens leaves the level on after a take', async (t) => {
  const at = await reopening(t);
  const { c, mic, pinLocked } = at;
  saysPrompt(at);
  const [open] = mic.holds;
  mic.holds = null;
  await c.start();
  open.resolve();
  await drain();
  await c.stop('held');
  await c.discard();
  await openTakeSettings(c.window, c.click);
  assert.equal(mic.tracks.at(-1).stopped, false);
  assert.equal(pinLocked(), false);
});

test('a list that came while a microphone opened counts too when that open is canceled', async (t) => {
  const { c, mic, list } = await reopening(t);
  await list([mic.devices[2]]);
  await setHash(c.window, 'recordings');
  await setHash(c.window, 'practice');
  assert.equal(mic.requests.at(-1).audio.deviceId.ideal, 'phone');
});

test('unplugging the microphone used before the chosen one leaves the level on after a take', async (t) => {
  const at = await snapshot(t, [], { inputs: ['desk', 'phone'] });
  const { c, mic, use, list } = at;
  saysPrompt(at);
  mic.holds = [];
  await use('phone');
  mic.holds = null;
  await closeTakeSettings(c.window, c.click);
  await c.start();
  await list([mic.devices[1]]);
  await c.stop('held');
  await c.discard();
  assert.equal(mic.requests.at(-1).audio.deviceId.ideal, 'phone');
  assert.equal(mic.tracks.at(-1).stopped, false);
});

// Firefox lets the person allow another input than the one the app asked for.
test('unplugging the chosen microphone keeps the one the browser opened in its place', async (t) => {
  const at = await snapshot(t, [], { inputs: ['desk', 'phone'] });
  const { c, mic, doc, use, list } = at;
  saysPrompt(at);
  mic.opens = 'phone';
  await use('desk');
  const phone = mic.devices[1];
  assert.equal(await list([phone]), 0);
  assert.equal(doc.querySelector('.va-mic select').value, 'phone');
  assert.equal(mic.tracks.at(-1).stopped, false);

  // The same during a take, when the level is off.
  await list([input('desk'), phone]);
  await use('desk');
  await closeTakeSettings(c.window, c.click);
  await c.start();
  await list([phone]);
  await c.stop('held');
  await c.discard();
  assert.equal(mic.tracks.at(-1).stopped, false);
});

// Firefox can ask before it opens another input, and its question stays up until it is answered.
test('the Microphone list follows the inputs while one is still opening', async (t) => {
  const { mic, doc, use, list } = await snapshot(t, [], { inputs: ['desk', 'phone'] });
  const [desk, phone] = mic.devices;
  const microphone = doc.querySelector('.va-mic select');
  mic.holds = [];
  await use('phone');
  await list([desk, phone, input('headset')]);
  assert.deepEqual(
    [...microphone.options].map((option) => option.value),
    ['desk', 'phone', 'headset']
  );
  assert.equal(microphone.value, 'phone');
  await list([desk, input('headset')]);
  assert.equal(microphone.value, 'desk');
  assert.equal(mic.holds.length, 1);
});

test('a microphone that is unplugged while it opens, and so fails, gives way to another one', async (t) => {
  const { mic, list } = await reopening(t);
  await list([mic.devices[2]]);
  const [open] = mic.holds;
  mic.holds = [];
  mic.refuse = 'NotReadableError';
  open.resolve();
  await drain();
  mic.refuse = null;
  assert.equal(mic.holds.length, 1);
  await release(mic);
  assert.equal(mic.requests.at(-1).audio.deviceId.ideal, 'phone');
  assert.equal(mic.tracks.at(-1).stopped, false);
});

test('once the permission has run out, no input that may be gone is offered or named', async (t) => {
  const { c, mic, doc, use, list } = await snapshot(t, [], { inputs: ['builtin', 'headset'] });
  const microphone = doc.querySelector('.va-mic select');
  const device = doc.querySelector('.va-transport__device');
  const shown = () => [
    [...microphone.options].map((option) => option.textContent),
    microphone.disabled,
    device.textContent,
  ];
  await use('headset');
  await closeTakeSettings(c.window, c.click);
  assert.deepEqual(shown(), [['builtin', 'headset'], false, 'headset']);

  // The headset is unplugged and the permission runs out.
  mic.permission = 'prompt';
  mic.tracks.at(-1).onended();
  await list([input('builtin')]);
  assert.deepEqual(shown(), [['Default microphone'], true, '']);
  await setHash(c.window, 'recordings');
  await setHash(c.window, 'practice');
  assert.deepEqual(shown(), [['Default microphone'], true, '']);

  // It is plugged in again, and Start asks for the microphone the person chose.
  await list([input('builtin'), input('headset')]);
  await c.start();
  assert.equal(mic.requests.at(-1).audio.deviceId.ideal, 'headset');
  await c.stop('held');
  await c.discard();
  assert.deepEqual(shown(), [['builtin', 'headset'], false, 'headset']);
});
