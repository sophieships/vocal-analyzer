// The speaker similarity model the release publishes, installed and removed from Settings. The
// e2e release publishes the fixture package (release-fixture.mjs), whose model is not the pinned
// one, so speaker inference reads it as incompatible once it is installed.
import { expect, test } from './fixtures.mjs';
import { startPreview } from '../../web/deploy/preview.mjs';
import { applicationCaches, controlled, openInstalledApplication } from './releases.mjs';
import { openSettings } from './runtime/studio.mjs';

const SPEAKER_PACKAGE_ID = 'wespeaker_voxceleb_resnet34@LM-7bb2f06e9df1-114537c08f23-ort1.24.3';
const packageCaches = (page) => applicationCaches(page, /^vocal-package-/);

test('Settings installs the speaker model, keeps it offline, and removes it', async ({
  page,
  browserName,
}) => {
  test.skip(
    browserName === 'webkit',
    'Playwright WebKit cannot open the application store and package cache together'
  );
  // A server of its own, stopped to take the site offline.
  const preview = await startPreview({ dir: process.env.E2E_RELEASE_DIR });
  try {
    await openInstalledApplication(page, preview.url);
    await openSettings(page);
    const speaker = page.locator(`[data-package="${SPEAKER_PACKAGE_ID}"]`);
    const status = speaker.getByRole('status');
    await expect(speaker.getByRole('heading', { name: 'Speaker similarity model' })).toBeVisible();
    await expect(status).toHaveText('Ready to install');
    await expect(speaker.locator('p.va-caption')).toHaveText(
      /Installing it downloads [\d.]+\s*MB once\.$/
    );
    expect(await packageCaches(page)).toEqual([]);
    await expect(async () => {
      if ((await status.textContent()) === 'Ready to install')
        await speaker.getByRole('button', { name: 'Install' }).click({ timeout: 5_000 });
      await expect(status).not.toHaveText('Ready to install', { timeout: 1_000 });
    }).toPass({ timeout: 20_000 });
    await expect(status).toHaveText(
      /^Installed\. [\d.]+\s*MB download, [\d.]+\s*MB on this device\.$/,
      { timeout: 20_000 }
    );
    await expect(speaker.locator('p.va-caption')).toHaveText(
      /^This version of Vocal Analyzer cannot use the installed model/
    );
    expect(await packageCaches(page)).toHaveLength(1);

    await preview.close();
    await page.reload({ waitUntil: 'commit' });
    await controlled(page);
    await openSettings(page);
    await expect(status).toHaveText(/^Installed\. /);
    await speaker.getByRole('button', { name: 'Remove', exact: true }).click();
    await expect(status).toHaveText('Ready to install');
    expect(await packageCaches(page)).toEqual([]);
  } finally {
    await preview.close();
  }
});
