// A browser that saved recordings with the version-1 store (web/app/storage/README.md) keeps
// them, their recording files and its preferences when the application opens the store at its
// current version.
import { expect, skipFirstRun, test } from './fixtures.mjs';
import { confirmRestore, silentWav, skipWithoutFileSystem, SPEECH_REPORT } from './seed.mjs';

const PROVENANCE = {
  settings: {},
  config: {},
  profile: {},
  runtime: { id: 'seed', version: '1' },
  models: [],
};

// Version-1 session rows have no audioType, which version 2 added. The older session kept its
// recording in the origin private file system under its audioId.
const SESSIONS = [
  {
    session: {
      id: 'legacy-1',
      filename: 'older-take',
      label: null,
      timestamp: '2026-08-01T09:00:00.000Z',
      has_audio: true,
      result: SPEECH_REPORT,
    },
    audioId: 'legacy-recording',
  },
  {
    session: {
      id: 'legacy-2',
      filename: 'newer-take',
      label: null,
      timestamp: '2026-08-02T09:00:00.000Z',
      has_audio: false,
      result: SPEECH_REPORT,
    },
    audioId: null,
  },
].map((row) => ({ ...row, provenance: PROVENANCE }));

const PREFERENCES = {
  revision: 3,
  value: {
    schema_version: 2,
    display: { resonance_unit: 'vtl_cm', default_timeline_zoom: 'full' },
  },
};

test('saved sessions, recordings and preferences of a version-1 store are kept and exported after the application upgrades it', async ({
  browser,
  page,
}) => {
  // The help pages share the application's origin and do not open its store, so the version-1
  // store is complete before the application first loads.
  await skipWithoutFileSystem(page, `${process.env.E2E_ORIGIN}/docs/`);
  await page.evaluate(
    async ({ sessions, preferences, recording }) => {
      const directory = await (await navigator.storage.getDirectory()).getDirectoryHandle(
        'vocal-analyzer',
        { create: true }
      );
      const writer = await (
        await directory.getFileHandle('legacy-recording', { create: true })
      ).createWritable();
      await writer.write(new Uint8Array(recording));
      await writer.close();
      await new Promise((resolve, reject) => {
        const opening = indexedDB.open('vocal-analyzer', 1);
        opening.onupgradeneeded = () => {
          for (const name of [
            'sessions',
            'jobs',
            'tombstones',
            'preferences',
            'settings',
            'models',
            'staging',
          ])
            opening.result.createObjectStore(name);
          for (const row of sessions)
            opening.transaction.objectStore('sessions').put(row, row.session.id);
          opening.transaction.objectStore('preferences').put(preferences, 'current');
        };
        opening.onsuccess = () => {
          opening.result.close();
          resolve();
        };
        opening.onerror = () => reject(opening.error);
      });
    },
    { sessions: SESSIONS, preferences: PREFERENCES, recording: [...silentWav().buffer] }
  );

  await page.goto(`${process.env.E2E_ORIGIN}/#recordings`);
  const rows = page.getByRole('region', { name: 'Recordings' }).getByRole('listitem');
  await expect(rows).toHaveCount(2);
  await expect(rows.nth(0)).toContainText('newer-take');
  await expect(rows.nth(1)).toContainText('older-take');
  await page.evaluate(() => {
    location.hash = '#progress';
  });
  // The saved resonance unit: the Progress trend's resonance view reads both sessions' formant
  // dispersion, 1166.5 Hz, as 17500 / 1166.5 = 15.0 cm of vocal tract length on its axis.
  await page
    .locator('#progress-view .va-trend')
    .getByRole('button', { name: 'Resonance', exact: true })
    .click();
  await expect(
    page.locator('#progress-view .va-trend-chart .va-trend-chart__value').first()
  ).toHaveText(/^1[45]\.\d$/);
  expect(
    await page.evaluate(
      async () =>
        (await indexedDB.databases()).find(({ name }) => name === 'vocal-analyzer').version
    )
  ).toBeGreaterThan(1);

  // A backup accepts a session only with an audio media type, which the upgrade gives every
  // version-1 row; restoring it elsewhere adds both sessions and the recording file.
  await page.evaluate(() => {
    location.hash = '#settings';
  });
  const downloaded = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Export backup' }).click();
  const backup = test.info().outputPath('version-1.vab');
  await (await downloaded).saveAs(backup);

  const restored = await browser.newContext();
  await restored.addInitScript(skipFirstRun);
  try {
    const other = await restored.newPage();
    await other.goto(`${process.env.E2E_ORIGIN}/#settings`);
    await other.getByLabel('Backup file').setInputFiles(backup);
    await confirmRestore(other);
    await expect(other.getByText(/^Restored 2 recordings\./)).toBeVisible();
    // The restore stores the recording under a new name. The silent recording is a 44-byte header and
    // 32,000 bytes of samples.
    expect(
      await other.evaluate(async () => {
        const directory = await (await navigator.storage.getDirectory()).getDirectoryHandle(
          'vocal-analyzer'
        );
        const sizes = [];
        for await (const handle of directory.values()) sizes.push((await handle.getFile()).size);
        return sizes;
      })
    ).toEqual([32_044]);
  } finally {
    await restored.close();
  }
});
