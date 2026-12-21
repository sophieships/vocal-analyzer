import { expect, test } from './fixtures.mjs';
import { fakeMicrophone, toneMicrophone } from './browsers.mjs';
import { startInstalledApp } from './installed-app.mjs';
import {
  chooseFeminineReference,
  chooseTakeSetting,
  openTakeSettings,
  takeLogged,
} from './releases.mjs';

test.use({ launchOptions: fakeMicrophone() });

async function start(page, steps) {
  await page.evaluate((plan) => {
    window.e2eTone = plan;
  }, steps);
  await page.getByRole('button', { name: 'Start', exact: true }).click();
  await expect(page.getByRole('button', { name: 'Stop', exact: true })).toBeVisible();
  return openTakeSettings(page);
}

async function stop(page, sheet) {
  await sheet.getByRole('button', { name: 'Close', exact: true }).click();
  await takeLogged(page);
  await page.getByRole('button', { name: 'Stop', exact: true }).click();
  const recap = page.getByRole('region', { name: 'Take recap' });
  await expect(recap).toBeVisible();
  await page.getByRole('button', { name: 'Discard', exact: true }).click();
  await page.getByRole('button', { name: 'Discard the take', exact: true }).click();
  await expect(recap).toBeHidden();
}

for (const mode of ['browser', 'installed']) {
  test(`${mode} Practice tracks a locked vowel on the next take until cleared`, async ({
    page,
    browserName,
  }) => {
    test.skip(browserName === 'webkit', 'Playwright WebKit has no fake microphone');
    test.setTimeout(90_000);
    const app = mode === 'installed' ? await startInstalledApp() : null;
    try {
      await page.addInitScript(toneMicrophone);
      await page.goto((app?.origin ?? process.env.E2E_ORIGIN) + '#practice');
      await chooseFeminineReference(page);
      await chooseTakeSetting(page, 'Show', 'Resonance');
      await page
        .getByRole('combobox', { name: 'Exercise', exact: true })
        .selectOption('resonance-target');
      await page.getByRole('combobox', { name: 'Vowel', exact: true }).selectOption('oo');
      await expect(page.getByRole('alert')).toHaveCount(0);

      const first = await start(page, [
        [160, 0.2],
        [180, 0.2],
        [200, 0.2],
      ]);
      await first.getByRole('button', { name: 'Calibrate vowel' }).click();
      await expect(first.locator('.va-snapshot__live')).toHaveText(
        /\((?:[5-9]\d|\d{3,}) voiced frames\)/
      );
      await first.getByRole('button', { name: 'Lock vowel baseline' }).click();
      const caption = first.locator('.va-snapshot__caption');
      await expect(caption).toContainText('Vowel baseline · oo, step 1');
      const baseline = await caption.innerText();
      await stop(page, first);

      // A transition from silence to a new reading rules out a stale match from the first take.
      const second = await start(page, [
        [0, 1.5],
        [180, 2],
      ]);
      await expect(second.locator('.va-snapshot__caption')).toHaveText(baseline);
      const live = second.locator('.va-snapshot__live');
      await expect(live).toHaveText('Hold your vowel to read live brightness shift.');
      await expect(live).toHaveText(/^Vowel shift: [−+]\d+\.\d%/);
      const clear = second.getByRole('button', { name: 'Clear vowel' });
      await clear.click();
      await expect(clear).toBeDisabled();
      await expect(second.locator('.va-snapshot__caption')).toBeEmpty();
      await expect(live).not.toContainText('Vowel shift:');
      await stop(page, second);
    } finally {
      await app?.close();
    }
  });
}
