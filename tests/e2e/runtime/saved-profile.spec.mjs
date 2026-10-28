// #1035 case (a), the browser half of ADR 0010: a saved report is presented under the current
// bands after a target override changes. The installed half is
// tests/test_web/test_saved_report_profile_api.py.
import { expect, test } from '../fixtures.mjs';
import { chooseFeminineReference } from '../releases.mjs';
import { SPEECH_WAV, analyze, libraryRows, openSettings, reportStatus } from './studio.mjs';

test('a saved report is presented under the current bands after a target override', async ({ page }) => {
  await page.goto(process.env.E2E_ORIGIN);
  // Analysed under the feminine reference profile: resonance band 1175-1300 Hz.
  await chooseFeminineReference(page);
  await analyze(page, SPEECH_WAV);

  await openSettings(page);
  const resonance = page.locator('.va-band-editor[data-metric="resonance"]');
  // Settings draws the editors again once the saved sessions load, with the last recording's
  // sentence; an edit typed before then lands in the field that redraw replaces.
  await expect(resonance.locator('.va-band-editor__last')).toBeVisible();
  // The high edge first, so the band stays valid between the two edits.
  await resonance.getByRole('spinbutton', { name: 'Resonance band, high edge' }).fill('1500');
  await resonance.getByRole('spinbutton', { name: 'Resonance band, high edge' }).press('Tab');
  await expect(resonance.getByRole('status')).toHaveText('Saved');
  await resonance.getByRole('spinbutton', { name: 'Resonance band, low edge' }).fill('1300');
  await resonance.getByRole('spinbutton', { name: 'Resonance band, low edge' }).press('Tab');
  await expect(resonance.getByRole('spinbutton', { name: 'Resonance band, low edge' })).toHaveValue('1300');
  await expect(resonance.getByRole('status')).toHaveText('Saved');

  await page.evaluate(() => { location.hash = '#studio'; });
  await libraryRows(page).filter({ hasText: 'cmu-slt-a0001.wav' }).getByRole('button', { name: /^cmu-slt-a0001\.wav / }).click();
  await expect(await reportStatus(page)).toHaveText('cmu-slt-a0001.wav - loaded from history');
  const top = page.locator('#studio-top');
  const line = top.locator('[data-block="report-profile"]');
  await expect(line).toHaveText('Bands from your feminine reference profile. Edit bands');
  await expect(line.getByRole('button')).toHaveCount(0);
  // The resonance scale draws the band the report is presented against: the current one.
  const edges = top.locator('.va-band-scale[data-metric="resonance"] .bs-edge');
  await expect(edges).toHaveText(['1300 Hz', '1500 Hz']);
});
