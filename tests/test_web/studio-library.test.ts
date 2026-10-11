import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { resolve } from 'node:path';
import test from 'node:test';
import '../web_golden/worker-url.mjs';
import type { ApplicationOperations } from '../../web/app/application/operations';

const { JSDOM } = createRequire(resolve(import.meta.dirname, '../web_golden/package.json'))('jsdom');
const { window } = new JSDOM('<body><div id="studio-library"></div></body>', { url: 'https://app.test/#analyze' });
Object.assign(globalThis, { window, document: window.document });
// The application and the rail read the page when they load, so they load after it exists.
const page = async () => ({
  ...await import('../../web/app/application/bootstrap'),
  studioLibrary: (await import('../../web/app/studio/studio-library')).studioLibrary,
});

const rows = () => [...window.document.querySelectorAll('.lib-row')].map(row => row.getAttribute('data-session-id'));

test('an older library answer arriving last does not replace a newer one', async () => {
  const { installApplication, studioLibrary } = await page();
  const answers: Array<(ids: string[]) => void> = [];
  installApplication({
    listSessions: () => new Promise(resolve => {
      answers.push(ids => resolve({ items: ids.map(id => ({ id, filename: `${id}.wav`, timestamp: '2026-10-11T00:00:00Z' })), errored: [], next_cursor: null }));
    }),
  } as unknown as ApplicationOperations);

  const older = studioLibrary.refresh();
  const newer = studioLibrary.refresh();
  answers[1](['kept', 'new']);
  await newer;
  answers[0](['kept', 'deleted']);
  await older;
  assert.deepEqual(rows(), ['kept', 'new']);
});
