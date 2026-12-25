// The gauge's label is hidden from screen readers, so the page has its note on the microphone in words.
// A live region is announced when its text changes while the page can be reached: a sheet makes the rest
// of the page unreachable, and what changed meanwhile is not announced when the sheet closes.
import assert from 'node:assert/strict';
import test from 'node:test';
import { deskTake, input, savedTake, snapshot, tagOf } from './practice-chain-fixture.mjs';
import { drain } from './practice-registry-fixture.mjs';
import {
  chooseSetting,
  closeTakeSettings,
  openTakeSettings,
} from '../web_golden/practice-take-settings.mjs';

const OTHER = 'Your mark was made with a different microphone, browser or site data.';
const UNKNOWN = "The app can't confirm that your mark was made with this microphone.";

const sheetGone = () => new Promise((resolve) => setTimeout(resolve, 250));

// `note` is what the page says of the mark's microphone; `said` is each text it took on while the page
// could be reached. A sheet that has just closed still covers the page in the browser's next frame.
function listen({ c, doc }) {
  const region = [...doc.querySelectorAll('.va-practice > [aria-live]')].at(-1);
  const said = [];
  let closed = 0;
  new c.window.MutationObserver((changes) => {
    if (
      changes.some(({ removedNodes }) => [...removedNodes].some((node) => node.matches?.('dialog')))
    )
      closed = performance.now();
  }).observe(doc.body, { childList: true });
  new c.window.MutationObserver(() => {
    const reached = !doc.querySelector('dialog[open]') && performance.now() - closed > 100;
    if (region.textContent)
      said.push(reached ? region.textContent : 'unheard: ' + region.textContent);
  }).observe(region, { childList: true, characterData: true, subtree: true });
  return { note: () => region.textContent, said };
}

// The desk microphone's take is pinned, and Take settings is closed.
async function pinnedDesk(t, inputs = ['desk', 'phone']) {
  const at = await snapshot(t, [deskTake], { inputs, sessions: { 'job-desk': 'desk' } });
  const { c, control, use } = at;
  c.M.application.patchPreferences = async (patch) => Object.assign(c.bodies.preferences, patch);
  if (inputs[0] !== 'desk') await use('desk');
  await c.click(control('Pin matching take'));
  await closeTakeSettings(c.window, c.click);
  await sheetGone();
  return { ...at, ...listen(at) };
}

for (const [opened, tag, label, note] of [
  ['that microphone', tagOf('desk'), '1100 Hz from a saved take on “ee” step 1.', ''],
  [
    'another microphone',
    tagOf('phone'),
    '1100 Hz from a saved take on “ee” step 1, different setup.',
    OTHER,
  ],
  [
    'a nameless microphone',
    null,
    '1100 Hz from a saved take on “ee” step 1, setup not known.',
    UNKNOWN,
  ],
]) {
  test(`a take on ${opened} says what changed, and a new default input leaves the mark's label alone`, async (t) => {
    const at = await pinnedDesk(t, ['default', 'desk']);
    const { c, mic, doc, pinLocked, list, said } = at;
    const mark = () => doc.querySelector('.lg-ref-label').textContent;
    const matched = mark();
    await c.click(c.hooks.ui.transportBtn);
    assert.equal(mark(), matched, 'nothing is known yet of the microphone the take opens');
    await c.clients.at(-1).options.onSetup(tag);
    c.clients.at(-1).cb.onStarted({});
    await drain();
    assert.equal(mark(), label);
    await list([input('default', 'headset'), mic.devices[1]]);
    assert.equal(mark(), label);
    await openTakeSettings(c.window, c.click);
    assert.equal(pinLocked(), label !== matched, "Pin goes by the take's microphone");
    await closeTakeSettings(c.window, c.click);
    await c.stop('job-new');
    assert.equal(at.note(), note);
    assert.deepEqual(said, note ? [note] : []);
    await c.discard();
    await openTakeSettings(c.window, c.click);
    assert.equal(pinLocked(), false, 'the level listens to the desk microphone again');
  });
}

test('the note follows the microphone when it is unplugged, chosen again and unplugged again', async (t) => {
  const at = await pinnedDesk(t);
  const { c, list, use, said } = at;
  await list([input('phone')]);
  assert.equal(at.note(), OTHER);
  await list([input('desk'), input('phone')]);
  await openTakeSettings(c.window, c.click);
  await use('desk');
  await closeTakeSettings(c.window, c.click);
  await sheetGone();
  assert.equal(at.note(), '');
  await list([input('phone')]);
  assert.deepEqual(said, [OTHER, OTHER]);
});

for (const [change, make] of [
  ['the microphone is unplugged', ({ list }) => list([input('phone')])],
  ['another microphone is chosen', ({ use }) => use('phone')],
]) {
  test(`when ${change} behind an open sheet, the note is said after it closes`, async (t) => {
    const at = await pinnedDesk(t);
    const { c, said } = at;
    await openTakeSettings(c.window, c.click);
    await make(at);
    await closeTakeSettings(c.window, c.click);
    // Something else redraws the snapshot at once.
    await c.M.prefs.patch({ layout: c.bodies.preferences.layout });
    await sheetGone();
    assert.deepEqual(said, [OTHER]);
  });
}

test('a sheet opened just after another closed still holds the note', async (t) => {
  const at = await pinnedDesk(t);
  const { c, list, said } = at;
  await openTakeSettings(c.window, c.click);
  await list([input('phone')]);
  await closeTakeSettings(c.window, c.click);
  await openTakeSettings(c.window, c.click);
  await sheetGone();
  assert.deepEqual(said, []);
  await closeTakeSettings(c.window, c.click);
  await sheetGone();
  assert.deepEqual(said, [OTHER]);
});

test('the note waits for the page after the last of two sheets', async (t) => {
  const at = await pinnedDesk(t);
  const { c, list, said } = at;
  await openTakeSettings(c.window, c.click);
  await list([input('phone')]);
  await closeTakeSettings(c.window, c.click);
  await openTakeSettings(c.window, c.click);
  await new Promise((resolve) => setTimeout(resolve, 150));
  await closeTakeSettings(c.window, c.click);
  await sheetGone();
  assert.deepEqual(said, [OTHER]);
});

test('a mark pinned from another microphone is told by Take settings, not again when it closes', async (t) => {
  const at = await pinnedDesk(t);
  const { c, doc, control, use, said } = at;
  await openTakeSettings(c.window, c.click);
  await c.click(control('Clear'));
  await use('phone');
  await c.click(control('Pin another take (exploration)'));
  const panel = () => doc.querySelector('.va-snapshot [aria-live]').textContent;
  assert.equal(
    panel(),
    'Your mark is 1100 Hz from a saved take on “ee” step 1, recorded Oct 1, 2026, with a different microphone, browser or site data.'
  );
  await closeTakeSettings(c.window, c.click);
  await sheetGone();
  assert.equal(at.note(), OTHER);
  assert.deepEqual(
    said.filter((text) => !text.startsWith('unheard')),
    []
  );
  await openTakeSettings(c.window, c.click);
  await use('desk');
  assert.equal(panel(), '', 'the microphone matches now');
  await use('phone');
  await c.click(control('Clear'));
  assert.equal(at.note(), '');
});

test('the contrast exercise has no mark, so the note waits for the exercise that has one', async (t) => {
  const at = await pinnedDesk(t);
  const { c, list, said } = at;
  await c.pick('resonance-contrast');
  await list([input('phone')]);
  assert.equal(at.note(), '');
  await c.pick('resonance-target');
  assert.deepEqual(said, [OTHER]);
  await c.pick('resonance-contrast');
  assert.equal(at.note(), '');
});

test('without the resonance gauge there is no mark, so the note waits for the gauge', async (t) => {
  const free = savedTake('free', 1100, '2026-10-01T10:00:00Z', { session_id: 'job-desk' });
  const at = await snapshot(t, [deskTake, free], {
    inputs: ['desk', 'phone'],
    sessions: { 'job-desk': 'desk' },
  });
  const { c, control, list } = at;
  c.M.application.patchPreferences = async (patch) => Object.assign(c.bodies.preferences, patch);
  await closeTakeSettings(c.window, c.click);
  await c.pick('');
  await openTakeSettings(c.window, c.click);
  await c.click(control('Pin matching take'));
  await closeTakeSettings(c.window, c.click);
  await c.chooseMetric('Pitch');
  await sheetGone();
  const heard = listen(at);
  await list([input('phone')]);
  assert.equal(heard.note(), '');
  await c.chooseMetric('Both');
  await sheetGone();
  assert.deepEqual(heard.said, [OTHER]);
});

test('Blind hides the gauge, and the note is still said', async (t) => {
  const at = await pinnedDesk(t);
  const { c, list, said } = at;
  await chooseSetting(c.window, 'Feedback', 'Blind', c.click);
  await sheetGone();
  await list([input('phone')]);
  assert.deepEqual(said, [OTHER]);
});
