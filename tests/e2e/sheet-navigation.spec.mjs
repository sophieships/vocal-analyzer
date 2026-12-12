import { expect, test } from './fixtures.mjs';
import { openProbe, openSample, pitch, sampleRow, useSheetApp } from './sheet-app.mjs';
import { openTakeSettings } from './releases.mjs';

useSheetApp();

test('navigation closes stacked sheets once, cancels decisions and focuses the library row', async ({
  page,
}) => {
  await openProbe(page);
  await page.setViewportSize({ width: 800, height: 900 });
  await page.evaluate(() => {
    const { openSheet, confirmSheet, installDevice, confirmRuntimeDownload } = window.sheetProbe;
    const opener = document.querySelector('#studio-top .va-explain');
    window.closeCounts = [0, 0];
    for (const [index, label] of ['First sheet', 'Second sheet'].entries()) {
      const control = document.createElement('button');
      control.textContent = label;
      openSheet({
        label,
        opener: index === 0 ? opener : document.activeElement,
        content: [control],
        onClose: () => {
          window.closeCounts[index] += 1;
        },
      });
    }
    window.confirmAnswer = confirmSheet(
      { title: 'Confirm the change?', body: 'Apply the change.', confirmLabel: 'Apply' },
      opener
    );
    installDevice({
      runtimeDownloadSize: async () => 16000000,
      runtimeInstalled: async () => false,
      earlierRuntimeStored: async () => false,
    });
    window.consentAnswer = confirmRuntimeDownload(() => {});
    window.openerFocuses = 0;
    opener.addEventListener('focus', () => {
      window.openerFocuses += 1;
    });
  });
  await expect(
    page.getByRole('dialog', { name: 'Download the analyzer to this browser?' })
  ).toBeVisible();
  await expect(page.locator('dialog[open]')).toHaveCount(4);
  await page.goBack();
  await expect(page).toHaveURL(/#recordings$/);
  await expect(page.locator('dialog[open]')).toHaveCount(0);
  await expect(sampleRow(page)).toBeFocused();
  expect(
    await page.evaluate(async () => ({
      counts: window.closeCounts,
      confirmed: await window.confirmAnswer,
      consented: await window.consentAnswer,
      openerFocuses: window.openerFocuses,
    }))
  ).toEqual({ counts: [1, 1], confirmed: false, consented: false, openerFocuses: 0 });
});

test('browser Back from Practice focuses an already-rendered reading', async ({ page }) => {
  await openSample(page);
  await page.getByRole('link', { name: 'Practice', exact: true }).click();
  const sheet = await openTakeSettings(page);
  await page.goBack();
  await expect(sheet).toHaveCount(0);
  await expect(
    page.locator('#studio-top').getByRole('heading', { name: /^Sample recording/ })
  ).toBeFocused();
});

test('browser Back closes a sheet in All measurements and focuses the reading', async ({
  page,
}) => {
  await openSample(page);
  const open = page.getByRole('button', { name: 'All measurements', exact: true });
  await open.press('Enter');
  const measurements = page.getByRole('region', { name: 'All measurements' });
  await measurements.getByRole('button', { name: 'Explain pitch', exact: true }).click();
  const sheet = page.getByRole('dialog', { name: 'Pitch' });
  await expect(sheet).toBeVisible();

  await page.goBack();
  await expect(sheet).toHaveCount(0);
  await expect(measurements).toBeHidden();
  await expect(open).toBeFocused();
});

test('same-URL Back keeps the confirmation opened by the destination', async ({ page }) => {
  await page.addInitScript(() => {
    window.addEventListener('popstate', () => window.confirmReturnToReading?.());
  });
  await openProbe(page);
  await page.getByRole('button', { name: 'All measurements', exact: true }).press('Enter');
  await page
    .getByRole('region', { name: 'All measurements' })
    .getByRole('button', { name: 'Explain pitch', exact: true })
    .click();
  await page.evaluate(() => {
    window.confirmReturnToReading = () => {
      window.destinationAnswer = window.sheetProbe.confirmSheet(
        {
          title: 'Reading decision?',
          body: 'Apply the change to this reading.',
          confirmLabel: 'Apply',
        },
        null
      );
    };
  });
  await page.goBack();
  await expect(page.getByRole('dialog', { name: 'Pitch' })).toHaveCount(0);
  const destination = page.getByRole('dialog', { name: 'Reading decision?' });
  await expect(destination.getByRole('button', { name: 'Keep it' })).toBeFocused();
  await destination.getByRole('button', { name: 'Apply' }).click();
  expect(await page.evaluate(() => window.destinationAnswer)).toBe(true);
});

test('navigation focuses Settings once its controls have loaded', async ({ page }) => {
  await openProbe(page);
  await pitch(page).click();
  const controls = page.getByRole('group', { name: 'Resonance unit' });
  try {
    await page.evaluate(() => {
      const { application } = window.sheetProbe;
      const getProfiles = application.getProfiles;
      const held = new Promise((resolve) => {
        window.releaseSettings = resolve;
      });
      application.getProfiles = async () => {
        window.profilesHeld = true;
        await held;
        return getProfiles();
      };
      window.focusLog = [];
      document.getElementById('settings-view').addEventListener('focusin', (event) => {
        window.focusLog.push(event.target.textContent.trim());
      });
      window.location.hash = 'settings';
    });
    await expect.poll(() => page.evaluate(() => window.profilesHeld)).toBe(true);
    await expect(page.getByRole('dialog', { name: 'Pitch' })).toHaveCount(0);
    await expect(controls).toBeHidden();
    expect(await page.evaluate(() => window.focusLog)).toEqual([]);
  } finally {
    await page.evaluate(() => window.releaseSettings?.());
  }
  await expect(controls).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Settings', exact: true })).toBeFocused();
  expect(await page.evaluate(() => window.focusLog)).toEqual(['Settings']);
});
