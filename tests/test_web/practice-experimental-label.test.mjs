// The Experimental label on the live resonance gauge and on Resonance Target, in the booted
// Practice surface, with the resonance gauge chosen by a saved layout.
import assert from 'node:assert/strict';
import test from 'node:test';
import { boot, drain } from './practice-registry-fixture.mjs';

async function setup(t) {
  const c = await boot(t);
  // A saved Practice layout with both gauges in the ring block, as the gauge picker saves it.
  c.bodies.preferences.layout = { practice: [{ id: 'ring', type: 'ring', fields: ['f0', 'formant_dispersion'] }] };
  await c.activate();
  await c.M.prefs.patch({ layout: c.bodies.preferences.layout });
  await drain();
  const doc = c.window.document;
  const gauge = metric => doc.querySelector(`.va-practice__gauge[data-metric="${metric}"]`);
  // The name row's words in order, the Explain control left out.
  const nameRow = metric => [...gauge(metric).querySelector('.lg-name').children]
    .filter(node => !node.classList.contains('va-explain')).map(node => node.textContent);
  const pickerTag = () => {
    const tag = doc.querySelector('.va-exercise-picker__head .va-chip');
    return tag && !tag.hidden ? tag.textContent : null;
  };
  return { c, doc, nameRow, pickerTag };
}

test('the live resonance gauge names itself Experimental beside its name; pitch does not', async t => {
  const { nameRow } = await setup(t);
  assert.deepEqual(nameRow('resonance'), ['Live resonance · F1–F3', 'Experimental']);
  assert.deepEqual(nameRow('pitch'), ['Pitch']);
});

test('the picker labels Resonance Target Experimental and drops the label for a pitch exercise', async t => {
  const { c, doc, pickerTag } = await setup(t);
  assert.equal(pickerTag(), null);
  await c.pick('resonance-target');
  assert.equal(doc.querySelector('.va-exercise-picker__title').textContent, 'Resonance Target');
  assert.equal(pickerTag(), 'Experimental');
  await c.pick('sovte-warmup');
  assert.equal(pickerTag(), null);
});

test('the picker offers Resonance Target by hand', async t => {
  const { c } = await setup(t);
  const options = [...c.hooks.ui.exerciseSelect.options].map(option => [option.value, option.textContent]);
  assert.ok(options.some(([value, text]) => value === 'resonance-target' && text === 'Resonance Target'), JSON.stringify(options));
});
