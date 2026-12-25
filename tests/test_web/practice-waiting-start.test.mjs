// A Start that waits for the microphone permission, and the person leaves Practice or presses again:
// it starts no take, asks for nothing more and leaves the page alone.
import assert from 'node:assert/strict';
import test from 'node:test';
import { deskTake, snapshot } from './practice-chain-fixture.mjs';
import { drain } from './practice-registry-fixture.mjs';
import { closeTakeSettings } from '../web_golden/practice-take-settings.mjs';
import { setHash } from '../web_golden/studio_app_harness.mjs';

// Practice on screen after the browser took its permission back, so Start has to ask.
async function unasked(t) {
  const at = await snapshot(t, [deskTake], {
    inputs: ['desk'],
    sessions: { 'job-desk': 'desk' },
  });
  const { c, mic, doc } = at;
  await closeTakeSettings(c.window, c.click);
  mic.permission = 'prompt';
  mic.tracks.at(-1).onended();
  await drain();
  return {
    ...at,
    press: () => c.click(c.hooks.ui.transportBtn),
    waits: () => /Waiting for your browser/.test(doc.body.textContent),
  };
}

for (const [name, route] of [
  ['leaving Practice', ['recordings']],
  ['leaving Practice and coming back', ['recordings', 'practice']],
]) {
  test(`${name} cancels a Start that waits for the browser's prompt`, async (t) => {
    const { c, mic, press, waits } = await unasked(t);
    mic.holds = [];
    await press();
    const [prompt] = mic.holds;
    mic.holds = null;
    assert.equal(waits(), true);
    for (const hash of route) await setHash(c.window, hash);
    assert.equal(waits(), false);
    prompt.resolve();
    await drain();
    assert.equal(c.clients.length, 0);
    assert.equal(mic.tracks.at(-1).stopped, route.length === 1);
  });

  for (const slow of ['device list', 'permission'])
    test(`${name} while the ${slow} is still read asks for nothing`, async (t) => {
      const { c, mic, doc, press, waits } = await unasked(t);
      const { mediaDevices, permissions } = c.window.navigator;
      const [owner, method] =
        slow === 'permission' ? [permissions, 'query'] : [mediaDevices, 'enumerateDevices'];
      const read = owner[method];
      let answer;
      owner[method] = () => new Promise((resolve) => (answer = async () => resolve(await read())));
      const asked = mic.requests.length;
      await press();
      const late = answer;
      owner[method] = read;
      for (const hash of route) await setHash(c.window, hash);
      const focused = doc.activeElement;
      await late();
      await drain();
      assert.equal(mic.requests.length, asked);
      assert.equal(waits(), false);
      assert.equal(doc.activeElement, focused);
      assert.equal(c.clients.length, 0);
    });
}

test('a refusal that comes after the person left says nothing on the page', async (t) => {
  const { c, mic, doc, press } = await unasked(t);
  mic.holds = [];
  await press();
  for (const hash of ['recordings', 'practice']) await setHash(c.window, hash);
  mic.refuse = 'NotAllowedError';
  mic.holds[0].resolve();
  await drain();
  assert.equal(doc.querySelector('.va-mic-recovery').textContent, '');
  assert.equal(c.hooks.ui.transportBtn.textContent.includes('Try again'), false);
  assert.equal(c.clients.length, 0);
});

for (const [name, inside] of [
  ['leaves the focus where it is', false],
  ['gives its focus back to Start', true],
])
  test(`the page that says the microphone is blocked goes once the level opens it, and ${name}`, async (t) => {
    const { c, mic, doc, press } = await unasked(t);
    mic.refuse = 'NotAllowedError';
    // Some browsers do not focus a button that is pressed, so Start is not always what had the focus.
    doc.activeElement.blur();
    await press();
    const page = doc.querySelector('.va-mic-recovery');
    assert.match(page.textContent, /blocked the microphone/);
    assert.match(c.hooks.ui.transport.root.textContent, /Try again/);

    // The person allows it in the browser's settings and comes back to Practice.
    mic.refuse = null;
    mic.permission = 'granted';
    mic.holds = [];
    await setHash(c.window, 'recordings');
    await setHash(c.window, 'practice');
    const link = doc.querySelector('a[href="#practice"]');
    const focused = inside ? page.querySelector('button') : link;
    focused.focus();
    mic.holds.forEach((hold) => hold.resolve());
    await drain();
    assert.equal(mic.tracks.at(-1).stopped, false);
    assert.equal(page.textContent, '');
    assert.doesNotMatch(c.hooks.ui.transport.root.textContent, /Try again|blocked/);
    assert.equal(doc.activeElement, inside ? c.hooks.ui.transportBtn : link);
  });

test('the notice of a take without a voice goes when Start is pressed, also when the microphone is then refused', async (t) => {
  const { c, mic, doc } = await snapshot(t, [deskTake], { inputs: ['desk'] });
  const { ui } = c.hooks;
  await closeTakeSettings(c.window, c.click);
  await c.start();
  c.clock.now += 3000;
  await c.click(ui.transportBtn);
  c.clients.at(-1).cb.onStopped('quiet');
  await drain();
  assert.match(doc.body.textContent, /No voice was heard/);

  mic.permission = 'prompt';
  mic.refuse = 'NotAllowedError';
  mic.tracks.at(-1).onended();
  await drain();
  await c.click(ui.transportBtn);
  assert.doesNotMatch(doc.body.textContent, /No voice was heard/);
  assert.match(doc.querySelector('.va-mic-recovery').textContent, /blocked the microphone/);
  assert.match(ui.transport.root.textContent, /Try again/);
});

test('a permission given after the person left takes back the page that says it is blocked', async (t) => {
  const { c, mic, doc, press } = await unasked(t);
  const blocked = () =>
    /blocked the microphone/.test(doc.querySelector('.va-mic-recovery').textContent);
  mic.refuse = 'NotAllowedError';
  await press();
  assert.equal(blocked(), true);
  mic.refuse = null;
  mic.holds = [];
  await press();
  const [prompt] = mic.holds;
  mic.holds = null;
  for (const hash of ['recordings', 'practice']) await setHash(c.window, hash);
  const elsewhere = doc.querySelector('a[href="#practice"]');
  elsewhere.focus();
  prompt.resolve();
  await drain();
  assert.equal(blocked(), false);
  assert.equal(doc.activeElement, elsewhere);
  assert.equal(c.clients.length, 0);
});

for (const [name, route] of [
  ['pressing Start again', []],
  ['pressing it again after leaving', ['recordings', 'practice']],
])
  test(`${name} leaves the newer notice up when the earlier Start is answered`, async (t) => {
    const { c, mic, doc, press, waits } = await unasked(t);
    mic.holds = [];
    await press();
    for (const hash of route) await setHash(c.window, hash);
    await press();
    assert.equal(mic.holds.length, 2);
    const focused = doc.activeElement;
    mic.holds[0].resolve();
    await drain();
    assert.equal(waits(), true);
    assert.equal(doc.activeElement, focused);
    assert.equal(c.clients.length, 0);
    mic.holds.slice(1).forEach((hold) => hold.resolve());
    await drain();
    assert.equal(waits(), false);
    assert.equal(c.clients.length, 1);
  });
