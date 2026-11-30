// The golden run of cents scoring and the adaptive pitch target (adaptive-target.mjs) in the
// installed app (installed-app.mjs), whose live and saved analysis run natively, on a 390 px phone
// at 200% text and at desktop width. Each run has an installed app of its own on empty folders.
// The scenario's decisions do not depend on the engine, so it runs in Chromium only, which also
// keeps the installed build to one.
import { expect, skipFirstRun, test } from './fixtures.mjs';
import { RUNS, adaptiveTargetRun, press } from './adaptive-target.mjs';
import { fakeMicrophone, toneMicrophone } from './browsers.mjs';
import { startInstalledApp } from './installed-app.mjs';

test.use({ launchOptions: fakeMicrophone() });

const installedMode = (app, request) => ({
  origin: app.origin,
  async stored() {
    const read = async (path) => (await request.get(`${app.origin}/api/v1/${path}`)).json();
    return {
      preferences: await read('preferences'),
      records: (await read('practice-records')).items,
    };
  },
  async seedHistory(page, file) {
    const restored = await request.post(`${app.origin}/api/v1/backup/restore`, {
      multipart: { file },
    });
    expect(restored.status()).toBe(200);
    await page.reload();
  },
  // The installed app's export, restored once Use my recordings has removed the saved anchor.
  async exportAndImport(page) {
    const backup = await request.get(`${app.origin}/api/v1/backup`);
    expect(backup.status()).toBe(200);
    await press(page, page.getByRole('button', { name: 'Use my recordings', exact: true }));
    await expect(page.locator('.va-target-provenance')).toContainText(
      'Anchor from your recordings'
    );
    expect((await this.stored()).preferences.target_overrides.pitch).toEqual({
      low: 200,
      high: 260,
    });
    const file = {
      name: 'installed.vab',
      mimeType: 'application/octet-stream',
      buffer: await backup.body(),
    };
    const restored = await request.post(`${app.origin}/api/v1/backup/restore`, {
      multipart: { file },
    });
    expect(restored.status()).toBe(200);
    await page.reload();
    return (await this.stored()).preferences;
  },
  // The native server analyzes a saved take while the next one records; the browser build makes
  // the live take wait instead. On a loaded machine the live analysis then drops audio, and the
  // adaptive target rightly calls the take too short or unclear to judge. Each take starts once no
  // saved take is still being analyzed.
  async startTake(page, pressKey) {
    const analyzing = async () =>
      (await (await request.get(`${app.origin}/api/v1/jobs`)).json()).items.length;
    await expect.poll(analyzing, { timeout: 120_000 }).toBe(0);
    await pressKey(page.getByRole('button', { name: 'Start', exact: true }));
  },
});

for (const run of RUNS) {
  test(`the adaptive target steps, holds and survives a backup in the installed app on ${run.name}`, async ({
    browser,
    browserName,
    request,
  }) => {
    test.skip(browserName !== 'chromium', 'The adaptive target decides the same in every engine');
    test.setTimeout(300_000);
    const app = await startInstalledApp();
    const context = await browser.newContext({ viewport: run.viewport, reducedMotion: 'reduce' });
    try {
      await context.addInitScript(skipFirstRun);
      await context.addInitScript(toneMicrophone);
      await context.addInitScript(run.textSize);
      await adaptiveTargetRun(await context.newPage(), installedMode(app, request));
    } finally {
      await context.close();
      await app.close();
    }
  });
}
