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

const ANALYSED = {
  key: 'feminine_reference', display_name: 'Feminine reference', basis: 'analysis' as const,
  matches_current: false, current_key: 'androgynous_reference', current_display_name: 'Androgynous reference',
};

function anchor() {
  const meta = window.document.getElementById('meta')!;
  meta.parentElement!.querySelector('[data-block="report-profile"]')?.remove();
  return meta;
}

test('a saved report names the profile it was analysed with and offers the current one', () => {
  const meta = anchor();
  let represented = 0;
  showReportProfile(meta, ANALYSED, () => { represented += 1; });

  const line = meta.parentElement!.querySelector('[data-block="report-profile"]')!;
  assert.equal(line.textContent, 'Bands from Feminine reference, the profile this take was analysed with. Your current bands, from Androgynous reference, differ. Re-present with current profile');
  line.querySelector('button')!.dispatchEvent(new window.Event('click'));
  assert.equal(represented, 1);
});

test('a report shown against the current profile names it and offers nothing', () => {
  const meta = anchor();
  showReportProfile(meta, {
    ...ANALYSED, key: 'androgynous_reference', display_name: 'Androgynous reference', basis: 'current', matches_current: true,
  }, () => assert.fail('No re-present control is shown.'));

  const line = meta.parentElement!.querySelector('[data-block="report-profile"]')!;
  assert.equal(line.textContent, 'Bands from Androgynous reference, your current profile.');
  assert.equal(line.querySelector('button'), null);
});

test('rendering again replaces the line, and a report without a presented profile removes it', () => {
  const meta = anchor();
  showReportProfile(meta, ANALYSED, null);
  showReportProfile(meta, ANALYSED, null);
  assert.equal(meta.parentElement!.querySelectorAll('[data-block="report-profile"]').length, 1);
  assert.equal(meta.parentElement!.querySelector('button'), null);

  showReportProfile(meta, undefined, null);
  assert.equal(meta.parentElement!.querySelector('[data-block="report-profile"]'), null);
});

test('a browser session read hands the runtime the stored report with the goal and bands current at read time', async () => {
  const { context } = await setup();
  const presentations: Array<{ basis: string; goal: string; pitch: unknown }> = [];
  const app = createBrowserApplication({ ...context, runtime: { ...context.runtime,
    async presentReport(value, presentation) {
      presentations.push({ basis: presentation.basis, goal: presentation.config.goal_profile, pitch: presentation.preferences.target_overrides?.pitch });
      return value;
    } } });
  const accepted = await app.startAnalysis(new File(['source'], 'voice.wav', { type: 'audio/wav' }), {});
  assert.equal(await terminal(app, accepted.job_id), 'done');
  await app.updateConfig({ goal_profile: 'androgynous_reference' });
  await app.patchPreferences({ target_overrides: { pitch: { low: 150, high: 170 } } });

  await app.getSession(accepted.job_id);
  await app.getSession(accepted.job_id, { profile: 'current' });

  assert.deepEqual(presentations, [
    { basis: 'analysis', goal: 'androgynous_reference', pitch: { low: 150, high: 170 } },
    { basis: 'current', goal: 'androgynous_reference', pitch: { low: 150, high: 170 } },
  ]);
  app.dispose(); context.store.close();
});
