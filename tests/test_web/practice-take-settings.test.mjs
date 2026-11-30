// The transport's two ends through a take, and Take settings opened from its Settings button, in
// the booted Practice surface (jsdom, so the desktop texts).
import assert from 'node:assert/strict';
import test from 'node:test';
import { boot, drain } from './practice-registry-fixture.mjs';
import { closeTakeSettings, openTakeSettings } from '../web_golden/practice-take-settings.mjs';

// What the transport says: its title (null once the clock replaces it), clock, caption and state word.
function ends(c) {
  const root = c.hooks.ui.transport.root;
  const read = (selector) => {
    const node = root.querySelector(selector);
    return node.hidden ? null : node.textContent;
  };
  return {
    title: read('.va-transport__title'),
    time: read('.va-transport__time'),
    caption: read('.va-transport__caption'),
    word: read('.va-transport__word'),
  };
}

// The open sheet's shown sections, by label.
const sections = (sheet) =>
  [...sheet.querySelectorAll('.va-take-settings__section')]
    .filter((node) => !node.hidden)
    .map((node) => node.querySelector('.va-take-settings__label, .va-field__label').textContent);

test('the transport says Ready, then Ready when you are, then runs the clock once the voice starts', async (t) => {
  const c = await boot(t);
  await c.activate();
  assert.deepEqual(ends(c), {
    title: 'Ready',
    time: null,
    caption: 'Press Start or Space.',
    word: null,
  });
  await c.start();
  assert.deepEqual(ends(c), {
    title: 'Ready when you are',
    time: null,
    caption: 'The clock starts when you speak.',
    word: 'Listening',
  });
  c.clock.now += 2_000;
  c.voice();
  await drain();
  c.hooks.renderLive();
  const live = ends(c);
  assert.equal(live.title, null);
  assert.match(live.time, /^0:0\d$/);
  assert.equal(live.caption, '');
  assert.equal(live.word, 'Recording');
});

test('Take settings shows Feedback, Show and Microphone in free practice, and no Show in an exercise', async (t) => {
  const c = await boot(t);
  await c.activate();
  const sheet = await openTakeSettings(c.window, c.click);
  assert.equal(sheet.querySelector('.va-sheet__title').textContent, 'Take settings');
  assert.deepEqual(sections(sheet), ['Feedback', 'Show', 'Microphone']);
  await closeTakeSettings(c.window, c.click);
  assert.equal(c.window.document.querySelector('.va-sheet'), null);
  await c.pick('phrase-read');
  assert.deepEqual(sections(await openTakeSettings(c.window, c.click)), ['Feedback', 'Microphone']);
});

test('during a take Show and Microphone wait while Feedback still changes', async (t) => {
  const c = await boot(t);
  await c.activate();
  await c.start();
  const sheet = await openTakeSettings(c.window, c.click);
  const disabled = (label) =>
    [...sheet.querySelectorAll(`[role="group"][aria-label="${label}"] button`)].map(
      (node) => node.disabled
    );
  assert.deepEqual(disabled('Show'), [true, true, true]);
  assert.deepEqual(disabled('Feedback'), [false, false, false]);
  assert.equal(sheet.querySelector('.va-mic select').disabled, true);
  await c.click(c.hooks.ui.feedbackButtons.blind);
  assert.equal(c.hooks.ui.main.getAttribute('data-fb'), 'blind');
  assert.equal(
    c.hooks.ui.feedbackNote.textContent,
    'Blind hides the gauge. You listen; the numbers wait for the recap.'
  );
});
