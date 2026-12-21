// A Practice take from a fake microphone, analyzed live by the application's WebAssembly core and
// in full, once saved, by the real acoustic runtime.
import { expect, test } from '../fixtures.mjs';
import { fakeMicrophone } from '../browsers.mjs';
import { startPracticeTake, takeLogged } from '../releases.mjs';
import {
  SPEECH_WAV,
  openSettings,
  practiceLogRow,
  removeRuntime,
  runtimePackage,
  savePracticeTake,
} from './studio.mjs';

test.use({ launchOptions: fakeMicrophone(SPEECH_WAV) });

test('a Practice take is saved to the practice log and is listed after a reload', async ({
  page,
}) => {
  await page.goto(process.env.E2E_ORIGIN);
  await savePracticeTake(page);
  await page.reload();
  const row = await practiceLogRow(page);
  // A take Practice saved reads like any other row (LIBRARY.md): its date and its length.
  const today = new Date().toLocaleDateString('en-US', { month: 'short', day: 'numeric' });
  await expect(row.locator('.va-row__caption')).toHaveText(new RegExp(`^${today}, 0:0\\d$`));
  await expect(row.locator('.va-row__num')).toHaveText(/^\d+ Hz$/);
  // The saved analysis makes the row open in Studio.
  await expect(row.locator('button.va-row__main')).toBeVisible();
});

test('removing the optional speaker model in another tab leaves Practice Save available', async ({
  context,
  page,
}) => {
  const settings = await context.newPage();
  await settings.goto(process.env.E2E_ORIGIN);
  await openSettings(settings);
  const runtime = runtimePackage(settings);
  await runtime.getByRole('button', { name: 'Install', exact: true }).click();
  await expect(runtime.getByRole('status')).toHaveText(/^Installed\. /);

  await page.goto(process.env.E2E_ORIGIN);
  await startPracticeTake(page);
  await takeLogged(page);
  await removeRuntime(settings);
  await expect(runtime.getByRole('status')).toHaveText('Ready to install');

  const stop = page.getByRole('button', { name: 'Stop', exact: true });
  await expect(stop).toBeEnabled();
  await stop.click();
  await expect(page.getByRole('region', { name: 'Take recap' })).toBeVisible();
  await page.getByRole('button', { name: 'Save and analyze', exact: true }).press('Enter');
  await expect(page.getByText('The full reading is ready')).toBeVisible();
});
