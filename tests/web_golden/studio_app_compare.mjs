import { createRequire } from 'node:module';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import assert from 'node:assert';
import { readFileSync } from 'node:fs';
import { defaultBootBodies, jsonResponse } from './boot-fetch.mjs';
import { FULL_RESULT, sessionPayload } from './studio_app_fixture.mjs';

import {
  FakeServer,
  TWO,
  boot,
  deleteRow,
  drain,
  libRow,
  openSessions,
  setHash,
  showsError,
  libraryPage,
} from './studio_app_harness.mjs';

const require = createRequire(import.meta.url);
const HERE = dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = resolve(HERE, '..', '..');
const compareLogic = require(resolve(REPO_ROOT, 'web/app/studio/compare-logic.ts'));

export async function compareReadingPassages() {
  const server = new FakeServer(TWO);
  const context = JSON.parse(
    readFileSync(new URL('../fixtures/web/take_context.json', import.meta.url))
  );
  context.exercise.id = 'phrase-read';
  context.supplied.passage_id = 'custom-1c8da3d098163095';
  const record = (id, context) => ({
    id,
    timestamp: '2026-06-02T10:00:00Z',
    duration_seconds: 5,
    exercise_id: 'phrase-read',
    context,
    ...Object.fromEntries(
      [
        'percent_in_target',
        'exercise',
        'exercise_adherence',
        'dispersion_estimator',
        'median_pitch_hz',
        'median_dispersion_hz',
        'target_low',
        'target_high',
        'session_id',
        'self_rating',
        'feedback_mode',
        'stage_kind',
        'plan_id',
      ].map((field) => [field, null])
    ),
  });
  const records = [record('s1-take', null), record('s2-take', context)];
  server.handlers.push((method, path) => {
    if (method !== 'GET') return;
    if (path === '/api/v1/practice-records')
      return jsonResponse({ items: records, deleted_ids: [] });
    const id = path.match(/^\/api\/v1\/sessions\/(s[12])$/)?.[1];
    if (id) return jsonResponse({ ...sessionPayload(id), record_id: `${id}-take` });
  });
  const { window, doc } = await boot(server);
  await setHash(window, 'recordings/s2/vs/s1');
  assert.strictEqual(window.location.hash, '#recordings');
  assert.strictEqual(doc.getElementById('studio-compare'), null);
  assert.match(doc.body.textContent, /Reading passages differ/);
  records[0].context = context;
  await setHash(window, 'recordings/s2/vs/s1');
  assert.strictEqual(doc.querySelector('#studio-compare h1')?.textContent, 'Compare s2 and s1');

  records[0].context = null;
  server.handlers.push((method, path) => {
    if (path === '/api/v1/preferences')
      return jsonResponse({
        ...defaultBootBodies().preferences,
        reference_recordings: { feminine_reference: 's1' },
      });
  });
  const reading = await boot(server, {}, 'recordings/s2');
  const buttons = reading.doc.querySelectorAll('.va-reading__actions button');
  [...buttons].find((b) => b.textContent === 'Compare').click();
  await drain();
  assert.strictEqual(reading.window.location.hash, '#recordings');
  assert.match(reading.doc.body.textContent, /Reading passages differ/);
  assert.strictEqual(
    libRow(reading.doc, 's2').querySelector('.va-row__main').getAttribute('aria-checked'),
    'true'
  );
}

// Select mode's Compare, with two rows selected, deep-links to #recordings/<a>/vs/<b>; the route opens
// the compare view from one fetch per take, and the view carries each take's
// stored contour. Deleting one of the two takes tears the view down.
export async function compareFromLibraryThenDeleteHalf() {
  const server = new FakeServer(TWO);
  const { window, doc, canvasCalls } = await boot(server);
  const button = (label) =>
    [...doc.querySelectorAll('#studio-library button')].find(
      (b) => b.textContent === label && !b.closest('[hidden]')
    );
  const count = () => doc.querySelector('.va-select-bar__count').textContent;
  // Escape leaves Select mode, back on Select.
  button('Select').click();
  assert.strictEqual(count(), '0 selected');
  libRow(doc, 's1')
    .querySelector('.va-row__main')
    .dispatchEvent(new window.KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
  assert.ok(doc.querySelector('.va-select-bar').hidden, 'Escape leaves Select mode');
  assert.strictEqual(doc.activeElement, button('Select'), 'focus returns to Select');
  button('Select').click();
  assert.ok(button('Compare').disabled, 'Compare waits for two');
  libRow(doc, 's1').querySelector('.va-row__main').click();
  assert.strictEqual(count(), '1 selected');
  libRow(doc, 's2').querySelector('.va-row__main').click();
  await drain();
  assert.strictEqual(count(), '2 selected');
  assert.strictEqual(window.location.hash, '#recordings', 'selecting rows opens nothing');
  button('Compare').click();
  await drain();
  assert.ok(doc.querySelector('.va-select-bar').hidden, 'Compare leaves Select mode');
  const pair = compareLogic.parseCompareArg(window.location.hash.replace(/^#recordings\//, ''));
  assert.ok(pair, `the Compare button routes to a compare deep link (${window.location.hash})`);
  assert.deepStrictEqual([pair.aId, pair.bId].sort(), ['s1', 's2']);
  assert.ok(doc.getElementById('studio-compare'), 'the compare view mounts');
  assert.strictEqual(server.count('GET', '/api/v1/sessions/s1'), 1, 'one fetch per take');
  assert.strictEqual(server.count('GET', '/api/v1/sessions/s2'), 1, 'one fetch per take');
  assert.deepStrictEqual(openSessions(doc), [], 'no single session is marked open during compare');

  // Both stored reports fall on 1 Jun, so the heading names the takes.
  assert.strictEqual(doc.querySelector('#studio-compare h1').textContent, 'Compare s2 and s1');
  assert.ok((canvasCalls.lineTo || 0) > 0, 'the overlay draws with the view');
  const textsBefore = 0;
  // Pitch-axis ticks (resonance ticks sit above 1000 Hz here): the axis must
  // reach down to the stored reference ranges (lowest 90 Hz) and up to the
  // stored contour (peak 320 Hz, above every range).
  const ticks = canvasCalls.texts
    .slice(textsBefore)
    .map(Number)
    .filter((n) => Number.isFinite(n) && n < 1000);
  assert.ok(
    ticks.some((t) => t <= 100),
    `the pitch axis spans the stored reference ranges: ${ticks}`
  );
  assert.ok(
    ticks.some((t) => t >= 300),
    `the pitch axis spans the stored contour: ${ticks}`
  );

  deleteRow(doc, pair.aId);
  await drain();
  assert.strictEqual(
    doc.getElementById('studio-compare'),
    null,
    'deleting a compared take closes compare'
  );
  assert.strictEqual(window.location.hash, '#recordings', 'the dangling compare link is dropped');
  assert.ok(!showsError(doc), 'the surface does not report an error');
}

// A median pitch of 166 Hz is within the 2 Hz tolerance of a band from 165 Hz: the recording's own
// page and Compare word it the same way.
export async function compareBandEdge() {
  const server = new FakeServer(TWO);
  server.handlers.push((method, path) => {
    const id = method === 'GET' && path.match(/^\/api\/v1\/sessions\/(s[12])$/)?.[1];
    if (!id) return;
    const session = sessionPayload(id);
    return jsonResponse({
      ...session,
      result: {
        ...session.result,
        metrics: FULL_RESULT.metrics.map((metric) =>
          metric.key === 'f0' ? { ...metric, value: 166 } : metric
        ),
        targets: { pitch: { low: 165, high: 255 } },
        near_margins: { pitch: 1 },
        band_edge_tolerances: { pitch: 2 },
      },
    });
  });
  const { window, doc } = await boot(server);
  const pitchStatus = (view) =>
    doc.querySelector(`${view} .va-band-scale[data-metric="pitch"] .va-status-pill`)?.textContent;
  await setHash(window, 'recordings/s1');
  assert.strictEqual(pitchStatus('.va-reading__heroes'), 'at the edge of your band');
  await setHash(window, compareLogic.compareArg('s2', 's1'));
  assert.strictEqual(pitchStatus('#studio-compare'), 'at the edge of your band');
}

// Leaving the compare route tears the view down; a plain #recordings/<id> after
// it opens a single session.
export async function compareRouteAway() {
  const server = new FakeServer(TWO);
  const { window, doc } = await boot(server);
  await setHash(window, compareLogic.compareArg('s2', 's1'));
  assert.ok(doc.getElementById('studio-compare'), 'the compare deep link opens compare');
  await setHash(window, 'progress');
  assert.strictEqual(
    doc.getElementById('studio-compare'),
    null,
    'leaving the route tears compare down'
  );
  await setHash(window, 'recordings/s2');
  assert.strictEqual(doc.getElementById('studio-compare'), null);
  assert.deepStrictEqual(openSessions(doc), ['s2'], 'a plain session link opens that session');

  // Close returns to the library, with focus on its Select.
  await setHash(window, compareLogic.compareArg('s2', 's1'));
  [...doc.querySelectorAll('#studio-compare button')]
    .find((b) => b.textContent === 'Close')
    .click();
  await drain();
  assert.strictEqual(window.location.hash, '#recordings');
  assert.strictEqual(doc.getElementById('studio-compare'), null, 'Close tears compare down');
  assert.ok(libraryPage(doc), 'Close returns to the library');
  assert.strictEqual(doc.activeElement.textContent, 'Select', 'focus returns to Select');
}

// Route changes and session loads share one load generation: only a real
// supersession cancels an in-flight load.
export async function loadGenerations() {
  // A bare route change with no compare open must not cancel a pending load.
  let server = new FakeServer(TWO);
  let booted = await boot(server);
  server.hold('s1');
  await setHash(booted.window, 'recordings/s1');
  await setHash(booted.window, 'progress');
  server.release('s1');
  await drain();
  assert.deepStrictEqual(
    openSessions(booted.doc),
    ['s1'],
    'a bare route change keeps the pending load'
  );

  // A -> B -> A before B resolves: B's late response must not replace A.
  server = new FakeServer(TWO);
  booted = await boot(server);
  await setHash(booted.window, 'recordings/s1');
  server.hold('s2');
  await setHash(booted.window, 'recordings/s2');
  await setHash(booted.window, 'recordings/s1');
  server.release('s2');
  await drain();
  assert.deepStrictEqual(
    openSessions(booted.doc),
    ['s1'],
    'returning to the open session cancels the pending one'
  );

  // Opening compare supersedes a pending single-session load.
  server = new FakeServer(TWO);
  booted = await boot(server);
  server.hold('s1');
  await setHash(booted.window, 'recordings/s1');
  await setHash(booted.window, compareLogic.compareArg('s2', 's1'));
  server.release('s1');
  await drain();
  assert.ok(booted.doc.getElementById('studio-compare'), 'compare stays open');
  assert.deepStrictEqual(openSessions(booted.doc), [], 'the superseded session does not load');
}
