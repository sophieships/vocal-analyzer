// A changed note on the mark is said once: in Take settings while that is open, else beside the gauge,
// whose label is hidden from screen readers. There it waits while the page draws no mark, and from Stop
// until the take is saved or discarded.
import assert from 'node:assert/strict';
import test from 'node:test';
import { deskTake, input, snapshot, tagOf } from './practice-chain-fixture.mjs';
import { drain } from './practice-registry-fixture.mjs';
import {
  chooseSetting,
  closeTakeSettings,
  openTakeSettings,
} from '../web_golden/practice-take-settings.mjs';

const SAME = 'Your mark is 1100 Hz from a saved take on “ee” step 1, recorded Oct 1, 2026.';
const OTHER = SAME.replace(/\.$/, ', with a different microphone, browser or site data.');
const UNKNOWN = SAME.replace(/\.$/, ', microphone not known.');

// What a screen reader can reach of the mark's announcements: an open sheet makes the page inert.
const heard = (doc) =>
  [...(doc.querySelector('dialog[open]') ?? doc).querySelectorAll('[aria-live]')]
    .filter((region) => !region.closest('[aria-hidden="true"], [hidden]'))
    .map((region) => region.textContent)
    .filter((text) => text.startsWith('Your mark'));

// The desk microphone's take is pinned, and Take settings is closed.
async function pinnedDesk(t) {
  const at = await snapshot(t, [deskTake], {
    inputs: ['desk', 'phone'],
    sessions: { 'job-desk': 'desk' },
  });
  const { c, doc, control } = at;
  c.M.application.patchPreferences = async (patch) => Object.assign(c.bodies.preferences, patch);
  await c.click(control('Pin matching take'));
  assert.deepEqual(heard(doc), [SAME]);
  await closeTakeSettings(c.window, c.click);
  assert.deepEqual(heard(doc), []);
  return at;
}

for (const [opened, tag, label, said] of [
  ['that microphone', tagOf('desk'), '1100 Hz from a saved take on “ee” step 1.', []],
  [
    'another microphone',
    tagOf('phone'),
    '1100 Hz from a saved take on “ee” step 1, different setup.',
    [OTHER],
  ],
  [
    'a nameless microphone',
    null,
    '1100 Hz from a saved take on “ee” step 1, setup not known.',
    [UNKNOWN],
  ],
]) {
  test(`a take on ${opened} says what changed, and a new default input leaves the mark's label alone`, async (t) => {
    const { c, mic, doc, control, pinLocked, use, list } = await snapshot(t, [deskTake], {
      inputs: ['default', 'desk'],
      sessions: { 'job-desk': 'desk' },
    });
    await use('desk');
    await c.click(control('Pin matching take'));
    await closeTakeSettings(c.window, c.click);
    const mark = () => doc.querySelector('.lg-ref-label').textContent;
    const matched = mark();
    await c.click(c.hooks.ui.transportBtn);
    assert.equal(mark(), matched, 'nothing is known yet of the microphone the take opens');
    await c.clients.at(-1).options.onSetup(tag);
    c.clients.at(-1).cb.onStarted({});
    await drain();
    assert.equal(mark(), label);
    assert.deepEqual(heard(doc), said);
    await list([input('default', 'headset'), mic.devices[1]]);
    assert.equal(mark(), label);
    await openTakeSettings(c.window, c.click);
    assert.equal(pinLocked(), label !== matched);
    await closeTakeSettings(c.window, c.click);
    // From Stop until the take is decided no announcement holds a resonance number.
    c.voice();
    c.clock.now += 5_000;
    await c.click(c.hooks.ui.transportBtn);
    assert.deepEqual(heard(doc), []);
    c.clients.at(-1).cb.onStopped('job-new');
    await drain();
    assert.deepEqual(heard(doc), []);
  });
}

test('Take settings says a changed note while it is open', async (t) => {
  const { c, doc, use } = await pinnedDesk(t);
  await openTakeSettings(c.window, c.click);
  await use('phone');
  assert.deepEqual(heard(doc), [OTHER]);
  await closeTakeSettings(c.window, c.click);
  assert.deepEqual(heard(doc), [], 'a note is said once');
});

for (const [name, leave, comeBack] of [
  [
    'the contrast exercise',
    ({ c }) => c.pick('resonance-contrast'),
    ({ c }) => c.pick('resonance-target'),
  ],
  [
    'Blind',
    ({ c }) => chooseSetting(c.window, 'Feedback', 'Blind', c.click),
    ({ c }) => chooseSetting(c.window, 'Feedback', 'Guide', c.click),
  ],
  [
    'a page without the resonance gauge',
    ({ c }) => c.chooseMetric('Pitch'),
    ({ c }) => c.chooseMetric('Both'),
  ],
]) {
  test(`${name} shows no mark, so a changed note is said once the mark is back`, async (t) => {
    const at = await pinnedDesk(t);
    await leave(at);
    // The desk microphone is unplugged, so the level opens the other one.
    assert.equal(await at.list([input('phone')]), 1);
    assert.deepEqual(heard(at.doc), []);
    await comeBack(at);
    await drain();
    assert.match(
      at.doc.querySelector('[data-metric="resonance"] .lg-ref-label').textContent,
      /, different setup\.$/
    );
    assert.deepEqual(heard(at.doc), [OTHER]);
    await leave(at);
    assert.deepEqual(heard(at.doc), []);
    await comeBack(at);
    await drain();
    assert.deepEqual(heard(at.doc), [], 'a note is said once');
  });
}

test('a microphone chosen in Take settings during the contrast exercise is told with the mark', async (t) => {
  const { c, doc, use } = await pinnedDesk(t);
  await c.pick('resonance-contrast');
  await openTakeSettings(c.window, c.click);
  await use('phone');
  assert.deepEqual(heard(doc), []);
  await closeTakeSettings(c.window, c.click);
  assert.deepEqual(heard(doc), []);
  await c.pick('resonance-target');
  assert.deepEqual(heard(doc), [OTHER]);
});

for (const mode of ['Guide', 'Blind']) {
  test(`Clear takes back the changed note of a mark in ${mode}`, async (t) => {
    const { c, doc, control, list } = await pinnedDesk(t);
    const choose = (name) => chooseSetting(c.window, 'Feedback', name, c.click);
    if (mode === 'Blind') await choose('Blind');
    await list([input('phone')]);
    assert.deepEqual(heard(doc), mode === 'Blind' ? [] : [OTHER]);
    await openTakeSettings(c.window, c.click);
    await c.click(control('Clear'));
    assert.deepEqual(heard(doc), ['Your mark was cleared.']);
    await closeTakeSettings(c.window, c.click);
    if (mode === 'Blind') await choose('Guide');
    assert.deepEqual(heard(doc), []);
  });
}

test('a note that changes while a take waits for its decision is said after it', async (t) => {
  const sessions = { 'job-desk': undefined };
  const { c, doc, control, finishAnalysis } = await snapshot(t, [deskTake], {
    inputs: ['desk'],
    sessions,
  });
  await c.click(control('Pin another take (exploration)'));
  assert.deepEqual(heard(doc), [UNKNOWN]);
  await closeTakeSettings(c.window, c.click);
  await c.click(c.hooks.ui.transportBtn);
  await c.clients.at(-1).options.onSetup(tagOf('desk'));
  c.clients.at(-1).cb.onStarted({});
  await drain();
  await c.stop('job-new');
  sessions['job-desk'] = 'desk';
  await finishAnalysis('job-desk');
  assert.equal(
    doc.querySelector('.lg-ref-label').textContent,
    '1100 Hz from a saved take on “ee” step 1.'
  );
  assert.deepEqual(heard(doc), []);
  await c.discard();
  assert.deepEqual(heard(doc), [SAME]);
});
