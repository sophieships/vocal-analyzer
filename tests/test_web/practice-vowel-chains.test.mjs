// Vowel chains on Resonance Target, in the booted Practice surface.
import assert from 'node:assert/strict';
import test from 'node:test';
import { readFileSync } from 'node:fs';
import { boot, drain, storedTake } from './practice-registry-fixture.mjs';

const catalog = JSON.parse(readFileSync(new URL('../../web/app/application/catalog.json', import.meta.url)));
const chains = catalog.exercises.feminine_reference.items.find(item => item.id === 'resonance-target').sequences;

async function setup(t) {
  const c = await boot(t);
  c.bodies.exercises.items.find(item => item.id === 'resonance-target').sequences = chains;
  await c.activate();
  await c.pick('resonance-target');
  const doc = c.window.document;
  const button = name => [...doc.querySelectorAll('.vowel-chains button')].find(node => node.textContent === name || node.getAttribute('aria-label') === name);
  const prompt = doc.querySelector('[data-block="chain_prompt"]');
  return { c, doc, button, prompt, text: () => [...prompt.children].map(node => node.textContent) };
}

test('the chain setup is an h3 section that names the dialect and the target word', async t => {
  const { doc, button, text } = await setup(t);
  const heading = doc.querySelector('.vowel-chains h3');
  assert.equal(heading.textContent, 'Vowel chains');
  await button('ah father').click(); await drain();
  assert.deepEqual(text(), ['ah · chain 1 · step 1 of 5', 'hot']);
  const notes = [...doc.querySelectorAll('.vowel-chains p')].map(node => node.textContent);
  assert.deepEqual(notes, [
    'ah as in father, in General American English; no r follows the vowel, because r moves the reading',
    'Chant it on one note first, then say it naturally.',
    'Compare readings on “hot”: the sounds around it move the reading.',
  ]);
});

test('Start freezes oo, chain 2, step 4 into the take; the controls lock and Save keeps it', async t => {
  const { c, doc, button, prompt, text } = await setup(t);
  await c.click(button('oo too'));
  await c.click(button('Chain 2'));
  for (let i = 0; i < 3; i++) await c.click(button('More complex'));
  assert.deepEqual(text(), ['oo · chain 2 · step 4 of 5', 'Lou’s cool soup at noon'.replace('’', "'")]);
  await c.start();
  const supplied = c.clients.at(-1).storedAtStart.context.supplied;
  assert.deepEqual([supplied.chain_vowel, supplied.chain_index, supplied.chain_step, supplied.start_segment_id], ['oo', 2, 4, 'oo-2-4']);
  assert.deepEqual([...doc.querySelectorAll('.vowel-chains button')].filter(node => !node.disabled).map(node => node.textContent), []);
  assert.equal(doc.querySelector('[aria-label="Sequence controls"]').hidden, true);
  // A selection change made around the lock leaves the running take's step alone.
  c.hooks.state.segmentCursors.set('chain-ee-1', 2);
  await c.click(button('ee see'));
  assert.equal(text()[0], 'oo · chain 2 · step 4 of 5');
  await c.stop('chain-held');
  const recordId = c.hooks.state.take.record_id;
  await c.click(c.hooks.ui.saveBtn);
  assert.equal(c.creates.length, 1);
  assert.deepEqual([c.creates[0].record_id, c.creates[0].chain_vowel, c.creates[0].chain_index, c.creates[0].chain_step], [recordId, 'oo', 2, 4]);
  assert.equal(prompt.querySelectorAll('[aria-live]').length, 1);
});

test('the step prompt sits just above the live gauges on a phone and on a desktop, never copied', async t => {
  const { c, doc, prompt } = await setup(t);
  assert.equal(prompt.nextElementSibling, c.hooks.ui.gaugeZone);
  c.phone.matches = true; c.phone.dispatchEvent(new c.window.Event('change')); await drain();
  assert.equal(prompt.nextElementSibling, c.hooks.ui.gaugeZone);
  assert.equal(doc.querySelectorAll('[data-block="chain_prompt"]').length, 1);
  assert.equal(doc.querySelectorAll('.chain-prompt-text').length, 1);
});

test('another exercise hides the chain and saves no chain fields', async t => {
  const { c, prompt } = await setup(t);
  await c.pick('phrase-read');
  assert.equal(prompt.hidden, true);
  await c.start();
  const supplied = c.clients.at(-1).storedAtStart.context.supplied;
  assert.deepEqual([supplied.chain_vowel, supplied.chain_index, supplied.chain_step], [null, null, null]);
});
