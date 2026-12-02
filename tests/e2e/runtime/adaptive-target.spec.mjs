// The golden run of cents scoring and the adaptive pitch target (../adaptive-target.mjs) in the
// browser release, whose live and saved analysis and exercise library run in the real acoustic
// runtime, on a 390 px phone at 200% text and at desktop width. The two runs use profiles of their
// own and run side by side. The golden scenario runs in Chromium; the engines share its decision
// code.
import { readFile } from 'node:fs/promises';
import { expect, skipFirstRun, test } from '../fixtures.mjs';
import { RUNS, adaptiveTargetRun, backupBody, press } from '../adaptive-target.mjs';
import { fakeMicrophone, toneMicrophone } from '../browsers.mjs';
import { restoreBackup, openSettingsSection, skipWithoutFileSystem } from '../seed.mjs';
import { runtimePackage } from './studio.mjs';

test.use({ launchOptions: fakeMicrophone() });
test.describe.configure({ mode: 'parallel' });

const origin = process.env.E2E_ORIGIN;
const pressRow = (page) => (row) => press(page, row);

// The application store's preferences and practice records (web/app/storage/README.md).
const stored = (page) =>
  page.evaluate(async () => {
    const done = (request) =>
      new Promise((resolve, reject) => {
        request.onsuccess = () => resolve(request.result);
        request.onerror = () => reject(request.error);
      });
    const db = await done(indexedDB.open('vocal-analyzer'));
    try {
      const tx = db.transaction(['preferences', 'settings']);
      const [preferences, records] = await Promise.all([
        done(tx.objectStore('preferences').get('current')),
        done(
          tx
            .objectStore('settings')
            .getAll(IDBKeyRange.bound('practice-record:', 'practice-record:￿'))
        ),
      ]);
      return { preferences: preferences?.value ?? null, records };
    } finally {
      db.close();
    }
  });

async function newProfile(browser, run) {
  const context = await browser.newContext({ viewport: run.viewport, reducedMotion: 'reduce' });
  await context.addInitScript(skipFirstRun);
  await context.addInitScript(toneMicrophone);
  await context.addInitScript(run.textSize);
  return context;
}

const browserMode = (browser, run) => ({
  origin,
  stored,
  // With saved recordings the exercise list comes from the analyzer, and no take has been saved
  // yet to download it, so the analyzer is installed from Settings before the restore.
  async seedHistory(page, file) {
    await page.goto(`${origin}#settings`);
    await openSettingsSection(page, 'Analyzer', pressRow(page));
    const runtime = runtimePackage(page);
    await press(page, runtime.getByRole('button', { name: 'Install', exact: true }));
    await expect(runtime.getByRole('status')).toHaveText(/^Installed\. /, { timeout: 240_000 });
    await restoreBackup(page, origin, file, pressRow(page));
  },
  // The export of this profile, imported into a new one.
  async exportAndImport(page) {
    await page.evaluate(() => {
      location.hash = '#settings';
    });
    await openSettingsSection(page, 'Storage and backup', pressRow(page));
    const downloaded = page.waitForEvent('download');
    await press(page, page.getByRole('button', { name: 'Export backup', exact: true }));
    const saved = test.info().outputPath('adaptive-target.vab');
    await (await downloaded).saveAs(saved);
    const buffer = await readFile(saved);
    expect(backupBody(buffer).preferences.target_overrides.pitch).toEqual(
      (await stored(page)).preferences.target_overrides.pitch
    );
    const context = await newProfile(browser, run);
    try {
      const fresh = await context.newPage();
      await restoreBackup(
        fresh,
        origin,
        { name: 'adaptive-target.vab', mimeType: 'application/octet-stream', buffer },
        pressRow(fresh)
      );
      return (await stored(fresh)).preferences;
    } finally {
      await context.close();
    }
  },
  async startTake(page, pressKey) {
    await pressKey(page.getByRole('button', { name: 'Start', exact: true }));
  },
});

for (const run of RUNS) {
  test(`the adaptive target steps, holds and survives a backup in the browser release on ${run.name}`, async ({
    browser,
    browserName,
  }) => {
    test.skip(browserName !== 'chromium', 'The golden scenario runs in Chromium');
    const context = await newProfile(browser, run);
    try {
      const page = await context.newPage();
      await skipWithoutFileSystem(page, origin);
      await adaptiveTargetRun(page, browserMode(browser, run));
    } finally {
      await context.close();
    }
  });
}
