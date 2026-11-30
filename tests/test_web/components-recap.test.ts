// Render tests for the recap's StepResults and TargetDecision components (#932): the step lines a
// cents score reads as, and the next take's target with Keep, the starting target's two choices
// and where focus goes after each.
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { resolve } from 'node:path';
import test from 'node:test';
import { stepResults } from '../../web/app/components/step-results';
import { targetDecision } from '../../web/app/components/target-decision';
import { centsSummary } from '../../web/app/practice/cents-scoring';

// The components touch the document only when called, so the page can come after the imports.
const { JSDOM } = createRequire(resolve(import.meta.dirname, '../web_golden/package.json'))(
  'jsdom'
);
const dom = new JSDOM('<body></body>', { url: 'http://localhost/' });
Object.assign(globalThis, { window: dom.window, document: dom.window.document });
const doc = dom.window.document as Document;

// 20 ms frames at these offsets with no gaps; `within` of them inside the tolerance.
const score = (errors: number[], within = 0) =>
  centsSummary({
    errors,
    within,
    scoredMs: errors.length * 20,
    intervalMs: errors.length * 20,
    qualityFine: true,
  });
const linesOf = (root: Element) =>
  [...root.querySelectorAll('.va-step-results__line')].map((node) => node.textContent);
const frames = (count: number, cents: number) => Array<number>(count).fill(cents);

test('offsets −200, −200, +200 and +200 read as a centered median, a 400-cent spread and none within', () => {
  // Sorted −200, −200, 200, 200: the median is (−200 + 200) / 2 = 0; the quartiles sit at indexes
  // 0.75 and 2.25, between the two −200s and between the two 200s, so the spread is 200 − (−200) = 400.
  const offsets = score([-200, -200, 200, 200]);
  assert.deepEqual(offsets, {
    medianOffsetCents: 0,
    offsetIqrCents: 400,
    scoredMs: 80,
    percentWithin: 0,
  });
  const results = stepResults();
  results.show([{ name: null, score: offsets, toleranceCents: 95 }]);
  assert.deepEqual(linesOf(results.root), [
    'Median centered (within 15 cents)',
    'Middle half of offsets spans 400 cents',
    '0% within ±95 cents of the target',
    'Scored 0.1 s of clear voicing; silence and uncertain frames are left out',
  ]);
  assert.equal(results.root.querySelector('h3'), null, 'a one-step take names no step');
});

test('the median names its side and its size in semitones', () => {
  const first = (errors: number[]) => {
    const results = stepResults();
    results.show([{ name: null, score: score(errors), toleranceCents: 95 }]);
    return linesOf(results.root)[0];
  };
  assert.equal(first([-100, -100, -100]), 'Median 100 cents below target, about 1 semitone');
  assert.equal(first([60, 60]), 'Median 60 cents above target, about half a semitone');
  assert.equal(first([20]), 'Median 20 cents above target, less than half a semitone');
  assert.equal(first([-16]), 'Median 16 cents below target, less than half a semitone');
  assert.equal(first([15]), 'Median centered (within 15 cents)');
});

test('the bimodal replay keeps its wide spread and a 7.9 s scored time beside the centered median', () => {
  // 198 frames at −294.4777 and 198 at +303.5011: spread 597.9788, shown as 598; 396 × 20 ms = 7.92 s, shown as 7.9.
  const results = stepResults();
  results.show([
    {
      name: null,
      score: score([...frames(198, -294.4777), ...frames(198, 303.5011)]),
      toleranceCents: 115,
    },
  ]);
  assert.deepEqual(linesOf(results.root), [
    'Median centered (within 15 cents)',
    'Middle half of offsets spans 598 cents',
    '0% within ±115 cents of the target',
    'Scored 7.9 s of clear voicing; silence and uncertain frames are left out',
  ]);
});

test('a step with no scored frame says so, and named steps keep their order', () => {
  const results = stepResults();
  results.show([
    { name: 'Speak', score: null, toleranceCents: 95 },
    { name: 'Chant', score: score(frames(600, 0), 600), toleranceCents: 95 },
  ]);
  const steps = [...results.root.querySelectorAll('.va-step-results__step')].map(
    (step) => step.textContent
  );
  assert.deepEqual(steps, [
    'SpeakNo voiced frames were scored',
    'ChantMedian centered (within 15 cents)Middle half of offsets spans 0 cents100% within ±95 cents of the target' +
      'Scored 12 s of clear voicing; silence and uncertain frames are left out',
  ]);
  results.show([]);
  assert.equal(results.root.childElementCount, 0);
});

function mounted() {
  const pressed: string[] = [];
  const decision = targetDecision({
    onKeep: () => pressed.push('keep'),
    onAccept: () => pressed.push('accept'),
    onDecline: () => pressed.push('decline'),
  });
  doc.body.replaceChildren(decision.root);
  const buttons = () =>
    [...decision.root.querySelectorAll('button')].map((node) => node.textContent);
  const press = (label: string) =>
    [...decision.root.querySelectorAll('button')]
      .find((node) => node.textContent === label)!
      .click();
  const line = () => decision.root.querySelector('.va-target-decision__line')!;
  return { decision, pressed, buttons, press, line };
}

test('before the reveal the decision is one neutral line with Keep, and kept it names no value', () => {
  const { decision, pressed, buttons, press, line } = mounted();
  assert.equal(decision.root.hidden, true, 'hidden until shown');
  decision.show({ kind: 'pending', kept: false });
  assert.equal(decision.root.hidden, false);
  assert.equal(line().textContent, "Saving can move the next take's target.");
  assert.deepEqual(buttons(), ["Keep today's target"]);
  // The owner answers Keep by showing the kept state, which removes the pressed button.
  decision.root
    .querySelector('button')!
    .addEventListener('click', () => decision.show({ kind: 'pending', kept: true }), {
      capture: true,
    });
  press("Keep today's target");
  assert.deepEqual(pressed, ['keep']);
  assert.equal(line().textContent, "The next take keeps today's target.");
  assert.deepEqual(buttons(), []);
  assert.equal(doc.activeElement, line(), 'focus goes to the line that replaced Keep');
  assert.doesNotMatch(decision.root.textContent!, /\d/);
});

test('after the reveal each state says where the next take goes', () => {
  const { decision, buttons, line } = mounted();
  const says = (state: Parameters<typeof decision.show>[0]) => {
    decision.show(state);
    return [line().textContent, buttons()];
  };
  assert.deepEqual(says({ kind: 'step', direction: 'up', next: '185.3 Hz' }), [
    'Next take: target steps up to 185.3 Hz when you save',
    ["Keep today's target"],
  ]);
  assert.deepEqual(says({ kind: 'step', direction: 'down', next: '150 Hz' }), [
    'Next take: target steps down to 150 Hz when you save',
    ["Keep today's target"],
  ]);
  assert.deepEqual(says({ kind: 'hold', target: '180 Hz', reason: 'spread', tolerance: 95 }), [
    'Next take: target stays at 180 Hz; moving it needs 4 in 5 scored frames within ±95 cents',
    [],
  ]);
  assert.deepEqual(says({ kind: 'hold', target: '200 Hz', reason: 'inside', tolerance: 115 }), [
    'Next take: target stays at 200 Hz, inside your band',
    [],
  ]);
  assert.deepEqual(says({ kind: 'kept', target: '180 Hz' }), [
    "Next take: target stays at 180 Hz (you kept today's target)",
    [],
  ]);
  assert.deepEqual(says({ kind: 'changed' }), [
    'Your band or anchor changed during this take, so the next target is not moved',
    [],
  ]);
  assert.deepEqual(says({ kind: 'offer', offered: '120 Hz', current: '180 Hz' }), [
    'Your pitch sat near 120 Hz in this take.',
    ['Use 120 Hz as my starting target', 'Keep the default 180 Hz'],
  ]);
  assert.deepEqual(says({ kind: 'accepted', target: '120 Hz' }), ['Next take: target 120 Hz', []]);
  assert.deepEqual(says({ kind: 'declined', target: '180 Hz' }), [
    'Next take: target stays at 180 Hz (you kept the default)',
    [],
  ]);
  decision.show(null);
  assert.equal(decision.root.hidden, true);
  assert.equal(decision.root.childElementCount, 0);
});

test('the starting target choices hand focus to the line, and a change that removes a focused button keeps focus in the block', () => {
  const { decision, pressed, press, line } = mounted();
  decision.show({ kind: 'offer', offered: '120 Hz', current: '180 Hz' });
  decision.root
    .querySelectorAll('button')[1]
    .addEventListener('click', () => decision.show({ kind: 'declined', target: '180 Hz' }), {
      capture: true,
    });
  press('Keep the default 180 Hz');
  assert.deepEqual(pressed, ['decline']);
  assert.equal(doc.activeElement, line());
  assert.equal(line().textContent, 'Next take: target stays at 180 Hz (you kept the default)');
  // A goal edit in another view turns a shown step into the changed state while Keep has focus.
  decision.show({ kind: 'step', direction: 'up', next: '185.3 Hz' });
  decision.root.querySelector('button')!.focus();
  decision.show({ kind: 'changed' });
  assert.equal(doc.activeElement, line());
});
