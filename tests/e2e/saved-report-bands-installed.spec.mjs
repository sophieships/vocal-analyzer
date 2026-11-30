// A reading left open beside the library is presented again under the bands Settings changed
// meanwhile (ADR 0010): from 1024 px Recordings keeps the open reading while Settings is shown, so
// returning through the sidebar must not leave it drawn against the old band. The installed app
// runs from this checkout (installed-app.mjs) with SPEECH_REPORT restored as take-1;
// runtime/saved-profile.spec.mjs is the browser build's case for a reading opened after the edit.
// The flow does not depend on the engine, so it runs in Chromium only.
import { expect, test } from './fixtures.mjs';
import { startInstalledApp } from './installed-app.mjs';
import { SPEECH_REPORT, backupFile } from './seed.mjs';

let app;

test.beforeAll(async ({ browserName, request }) => {
  test.skip(
    browserName !== 'chromium',
    'Presenting a reading again works the same in every engine'
  );
  test.setTimeout(240_000);
  app = await startInstalledApp();
  const take = {
    id: 'take-1',
    filename: 'take-1.wav',
    label: null,
    timestamp: '2026-10-01T10:00:00.000Z',
    has_audio: true,
    result: SPEECH_REPORT,
  };
  const restored = await request.post(`${app.origin}/api/v1/backup/restore`, {
    multipart: { file: backupFile([take], { audio: true }) },
  });
  expect(restored.status()).toBe(200);
  // The feminine reference's resonance band is 1175-1300 Hz. Chosen here, so the test's one visit
  // to Settings is its first: each visit draws the band editors again once the recordings load.
  const goal = await request.put(`${app.origin}/api/v1/config`, {
    data: { goal_profile: 'feminine_reference' },
  });
  expect(goal.status()).toBe(200);
});

test.afterAll(async () => {
  await app?.close();
});

test('a band edited in Settings redraws the reading left open in Recordings', async ({ page }) => {
  await page.goto(`${app.origin}#recordings/take-1`);
  const edges = page.locator('#studio-top .va-band-scale[data-metric="resonance"] .bs-edge');
  await expect(edges).toHaveText(['1175 Hz', '1300 Hz']);

  const sidebar = page.locator('body > aside.va-sidebar');
  await sidebar.getByRole('link', { name: 'Settings', exact: true }).click();
  const resonance = page.locator('.va-band-editor[data-metric="resonance"]');
  // The editors are drawn again with the last recording's sentence once the recordings load.
  await expect(resonance.locator('.va-band-editor__last')).toBeVisible();
  // The high edge first, so the band stays valid between the two edits.
  const high = resonance.getByRole('spinbutton', { name: 'Resonance band, high edge' });
  await high.fill('1500');
  await high.press('Tab');
  await expect(resonance.getByRole('status')).toHaveText('Saved');
  // The low edge is saved as the sidebar link takes the focus, so the person is back in Recordings
  // before the save is answered; the reading follows the save when it lands.
  const low = resonance.getByRole('spinbutton', { name: 'Resonance band, low edge' });
  await low.fill('1300');

  await sidebar.getByRole('link', { name: 'Recordings', exact: true }).click();
  await expect(page).toHaveURL(/#recordings\/take-1$/);
  await expect(edges).toHaveText(['1300 Hz', '1500 Hz']);
});
