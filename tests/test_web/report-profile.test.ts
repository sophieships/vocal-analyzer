import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { resolve } from 'node:path';
import test from 'node:test';
import { createBrowserApplication } from '../../web/app/application/browser';
import { showReportProfile } from '../../web/app/studio/report-profile';
import { setup, terminal } from './browser-application-fixture';

const { JSDOM } = createRequire(resolve(import.meta.dirname, '../web_golden/package.json'))('jsdom');
const { window } = new JSDOM('<body><div><p id="meta"></p></div></body>');
Object.assign(globalThis, { document: window.document });

const ANDROGYNOUS = { key: 'androgynous_reference', display_name: 'Androgynous reference' };

function anchor() {
  const meta = window.document.getElementById('meta')!;
  meta.parentElement!.querySelector('[data-block="report-profile"]')?.remove();
  return meta;
}

test('a saved report names the current profile its bands come from', () => {
  const meta = anchor();
  showReportProfile(meta, ANDROGYNOUS);

  const line = meta.parentElement!.querySelector('[data-block="report-profile"]')!;
  assert.equal(line.textContent, 'Bands from Androgynous reference, your current profile.');
  assert.equal(line.querySelector('button'), null);
});

test('rendering again replaces the line, and a report without a presented profile removes it', () => {
  const meta = anchor();
  showReportProfile(meta, ANDROGYNOUS);
  showReportProfile(meta, ANDROGYNOUS);
  assert.equal(meta.parentElement!.querySelectorAll('[data-block="report-profile"]').length, 1);

  showReportProfile(meta, undefined);
  assert.equal(meta.parentElement!.querySelector('[data-block="report-profile"]'), null);
});

test('a browser session read hands the runtime the stored report with the goal and bands current at read time', async () => {
  const { context } = await setup();
  const presentations: Array<{ goal: string; pitch: unknown }> = [];
  const app = createBrowserApplication({ ...context, runtime: { ...context.runtime,
    async presentReport(value, presentation) {
      presentations.push({ goal: presentation.config.goal_profile, pitch: presentation.preferences.target_overrides?.pitch });
      return value;
    } } });
  const accepted = await app.startAnalysis(new File(['source'], 'voice.wav', { type: 'audio/wav' }), {});
  assert.equal(await terminal(app, accepted.job_id), 'done');
  await app.updateConfig({ goal_profile: 'androgynous_reference' });
  await app.patchPreferences({ target_overrides: { pitch: { low: 150, high: 170 } } });

  await app.getSession(accepted.job_id);

  assert.deepEqual(presentations, [{ goal: 'androgynous_reference', pitch: { low: 150, high: 170 } }]);
  app.dispose(); context.store.close();
});
