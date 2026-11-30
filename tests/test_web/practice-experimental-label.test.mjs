// The Experimental label on the live resonance gauge and on Resonance target, in the booted
// Practice surface, with the resonance gauge chosen by a saved layout. The exercise list is the
// shipped feminine library from catalog.json, whose Resonance target is unscored and has no
// targets, so a Practice that dropped unscored exercises would fail the picker tests.
import assert from 'node:assert/strict';
import test from 'node:test';
import { readFileSync } from 'node:fs';
import { boot, drain } from './practice-registry-fixture.mjs';

const catalog = JSON.parse(
  readFileSync(new URL('../../web/app/application/catalog.json', import.meta.url))
);
const shipped = catalog.exercises.feminine_reference;

async function setup(t) {
  const c = await boot(t);
  c.bodies.exercises = structuredClone(shipped);
  // A saved Practice layout with both gauges in the ring block, as the gauge picker saves it.
  c.bodies.preferences.layout = {
    practice: [{ id: 'ring', type: 'ring', fields: ['f0', 'formant_dispersion'] }],
  };
  await c.activate();
  await c.M.prefs.patch({ layout: c.bodies.preferences.layout });
  await drain();
  const doc = c.window.document;
  const gauge = (metric) => doc.querySelector(`.va-practice__gauge[data-metric="${metric}"]`);
  // The name row's words in order, the Explain control left out.
  const nameRow = (metric) =>
    [...gauge(metric).querySelector('.lg-name').children]
      .filter((node) => !node.classList.contains('va-explain'))
      .map((node) => node.textContent);
  const pickerTag = () => {
    const tag = doc.querySelector('.va-exercise-picker__head .va-chip');
    return tag && !tag.hidden ? tag.textContent : null;
  };
  return { c, doc, nameRow, pickerTag };
}

test('the live resonance gauge names itself Experimental beside its name; pitch does not', async (t) => {
  const { nameRow } = await setup(t);
  assert.deepEqual(nameRow('resonance'), ['Resonance (F1–F3)', 'Experimental']);
  assert.deepEqual(nameRow('pitch'), ['Pitch']);
});

test("the resonance gauge's Explain names the same tier as its chip and describes the live estimate", async (t) => {
  const { doc } = await setup(t);
  doc.querySelector('.va-practice__gauge[data-metric="resonance"] .va-explain').click();
  const sheet = doc.querySelector('.va-explain-sheet');
  assert.equal(sheet.querySelector('.va-sheet__title').textContent, 'Resonance (F1–F3)');
  assert.equal(sheet.querySelector('.va-evidence__label').textContent, 'Evidence: Experimental');
  assert.match(
    sheet.querySelector('.va-sheet__body').textContent,
    /^How bright or dark your voice sounds as you speak, from the spacing of your first three formants/
  );
  assert.equal(
    sheet.querySelector('.va-explain-sheet__links a').getAttribute('href'),
    '/docs/practice#live-numbers-are-not-the-saved-analysis'
  );
});

test('the picker labels Resonance target Experimental and drops the label for a pitch exercise', async (t) => {
  const { c, doc, pickerTag } = await setup(t);
  assert.equal(pickerTag(), null);
  await c.pick('resonance-target');
  assert.equal(doc.querySelector('.va-exercise-picker__title').textContent, 'Resonance target');
  assert.equal(pickerTag(), 'Experimental');
  await c.pick('sovte-warmup');
  assert.equal(pickerTag(), null);
});

test('the picker offers the shipped, unscored Resonance target by hand', async (t) => {
  const resonance = shipped.items.find((item) => item.id === 'resonance-target');
  assert.deepEqual([resonance.scoring_enabled, resonance.targets], [false, []]);
  const { c } = await setup(t);
  const options = [...c.hooks.ui.exerciseSelect.options].map((option) => [
    option.value,
    option.textContent,
  ]);
  assert.ok(
    options.some(([value, text]) => value === 'resonance-target' && text === 'Resonance target'),
    JSON.stringify(options)
  );
});
