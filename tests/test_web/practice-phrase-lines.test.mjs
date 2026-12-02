import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { boot, drain, plain, storedTake } from './practice-registry-fixture.mjs';

const { exercises } = JSON.parse(
  readFileSync(new URL('../../web/app/application/catalog.json', import.meta.url))
);

async function openExercise(t, id) {
  const c = await boot(t);
  c.bodies.exercises = exercises.feminine_reference;
  await c.activate();
  await c.pick(id);
  return c;
}

function packetAt(c, timestamp_s) {
  c.clock.capture = timestamp_s;
  c.clients.at(-1).cb.onPacket({
    frame: { timestamp_s, duration_s: 0.02, voiced: true, f0_hz: 180, rms_dbfs: -18 },
  });
}

test('a reading line waits through the contour clock, and Previous restores it in Blind', async (t) => {
  const c = await openExercise(t, 'phrase-read');
  await c.M.prefs.patch({ surface_display: { practice: { feedback_mode: 'blind' } } });
  const passage = c.window.document.querySelector('.va-reading-passage');
  const line = passage.querySelector('[aria-live]');
  const [previous, next] = passage.querySelectorAll('button');
  for (let i = 0; i < 3; i++) await c.click(next);
  await c.start();
  for (const time of [0, 9.2, 18.1]) {
    packetAt(c, time);
    await drain();
    assert.equal(
      line.textContent,
      'Then I sat down on a bench in the sunshine and watched the shoppers pass.'
    );
  }
  await c.click(next);
  assert.equal(line.textContent, 'Should we go back next week?');
  await c.click(previous);
  assert.equal(
    line.textContent,
    'Then I sat down on a bench in the sunshine and watched the shoppers pass.'
  );
  await c.stop('held');
  await c.discard();
});

test('a take saves exactly the two sentences it displayed, in order of first appearance', async (t) => {
  const c = await openExercise(t, 'phrase-read');
  const [previous, next] = c.window.document.querySelectorAll('.va-reading-passage button');
  await c.click(next);
  await c.click(next);
  await c.start();
  const id = c.hooks.state.take.record_id;
  await c.click(previous);
  packetAt(c, 1);
  await c.click(next);
  c.clock.capture = 3;
  await c.stop('held');
  const stored = await storedTake(c.window, id);
  assert.deepEqual(plain(stored.context.supplied.text_ids), ['honey', 'shore', 'honey']);
  await c.click(c.hooks.ui.saveBtn);
  assert.equal(
    c.creates[0].phrase_text,
    'I bought some bread, a bag of green apples and a small pot of honey.\n' +
      'The air was cool and fresh, and boats were tied up near the shore.'
  );
});

test('Pitch stair exposes syllables and levels in contour order and changes phrase at the loop', async (t) => {
  const c = await openExercise(t, 'pitch-stair');
  const steps = c.window.document.querySelector('[aria-label="Pitch stair steps"]');
  await c.start();
  packetAt(c, 9.9);
  await drain();
  assert.equal(steps.textContent, "Call (low)me (mid)when (high)you're (mid)home (low)");
  packetAt(c, 10.1);
  await drain();
  assert.equal(steps.textContent, "I'll (low)see (mid)you (high)at (mid)noon (low)");
  await c.stop('held');
  await c.discard();
});
