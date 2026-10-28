// #1035 case (a), the browser half of ADR 0007 point 4: a saved report keeps the profile snapshot
// it was analysed under after a target override changes, until the person re-presents it under
// the current profile. The installed half is tests/test_web/test_saved_report_profile_api.py.
import { expect, test } from '@playwright/test';
import { SPEECH_WAV, analyze, libraryRows, openSettings, reportStatus } from './studio.mjs';

test('a saved report keeps its analysis-time bands after a target override until it is re-presented', async ({ page }) => {
  await page.goto(process.env.E2E_ORIGIN);
  // Analysed under the default feminine reference profile: resonance band 1175-1300 Hz.
  await analyze(page, SPEECH_WAV);

  await openSettings(page);
  // The high edge first, so the band stays valid between the two edits.
  const resonance = page.locator('.va-band-editor[data-metric="resonance"]');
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
  await expect(line).toHaveText('Bands from Feminine reference, the profile this take was analysed with. Your current bands, from Feminine reference, differ. Re-present with current profile');
  // The recording's formant dispersion (about 1167 Hz) is off both bands, so the verdict names
  // the resonance band it is presented against.
  await expect(top).toContainText('1175–1300 Hz target band');
  await expect(top).not.toContainText('1300–1500 Hz');

  await line.getByRole('button', { name: 'Re-present with current profile' }).click();
  await expect(top.locator('[data-block="report-profile"]')).toHaveText('Bands from Feminine reference, your current profile.');
  await expect(top).toContainText('1300–1500 Hz target band');
  await expect(top).not.toContainText('1175–1300 Hz');
});
