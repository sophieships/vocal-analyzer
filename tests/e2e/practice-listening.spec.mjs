import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { expect, test } from './fixtures.mjs';
import { fakeMicrophone } from './browsers.mjs';
import { startInstalledApp } from './installed-app.mjs';
import { chooseTakeSetting, startPracticeTake, takeLogged } from './releases.mjs';
import { backupFile, restoreBackup, SPEECH_REPORT } from './seed.mjs';

const speech = resolve(import.meta.dirname, '../../spikes/fixtures/cmu-slt-a0001.wav');
test.use({ launchOptions: fakeMicrophone(speech) });

function savedPractice(audio = readFileSync(speech)) {
  const settings = [1, 2, 3, 4].map((day) => {
    const id = 'e5717a7e-0000-4000-8000-00000000000' + day;
    const value = {
      id,
      timestamp: new Date(2026, 0, day, 12).toISOString(),
      duration_seconds: 4,
      median_pitch_hz: 190,
      median_dispersion_hz: null,
      dispersion_estimator: null,
      percent_in_target: day * 10,
      target_low: 165,
      target_high: 255,
      exercise: day === 1 ? null : 'Carryover',
      exercise_id: day === 1 ? null : 'carryover-prompt',
      exercise_adherence: day === 1 ? null : day * 15,
      feedback_mode: day === 1 ? 'guide' : 'blind',
      session_id: day === 4 ? 'reference' : null,
      self_rating: null,
      plan_id: null,
      stage_kind: null,
    };
    return { key: 'practice-record:' + id, value };
  });
  const { id, timestamp } = settings.at(-1).value;
  return backupFile(
    [
      {
        id: 'reference',
        record_id: id,
        timestamp,
        filename: 'reference.wav',
        label: 'Carryover',
        has_audio: true,
        result: SPEECH_REPORT,
      },
    ],
    { settings, audio }
  );
}

for (const width of [390, 1280]) {
  test(
    'Blind listening, retention and speech details at width ' + width,
    async ({ page, browserName }) => {
      test.skip(browserName !== 'chromium', 'Uses file-backed microphone capture');
      test.setTimeout(60000);
      await page.setViewportSize({ width, height: 844 });
      const origin = process.env.E2E_ORIGIN;
      await restoreBackup(page, origin, savedPractice());
      await page.goto(origin + '#progress');
      const progress = page.locator('#progress-view');
      await expect(progress).toContainText('Blind retention on later days · 3 takes');
      await expect(progress).toContainText('spontaneous speech · 3 takes');
      await expect(progress).toContainText('30%, 45%, 60%');
      await expect(progress).toContainText('6696 Hz');
      await expect(progress).toContainText('34.1 Hz');
      await page.goto(origin + '#practice');
      await chooseTakeSetting(page, 'Feedback', 'Blind');
      await startPracticeTake(page);
      await takeLogged(page, 3.5);
      const press = (name) => page.getByRole('button', { name, exact: true }).click();
      const recap = page.getByRole('region', { name: 'Take recap' });
      await page.evaluate(
        (draw) => {
          Math.random = () => draw;
        },
        width === 390 ? 0.1 : 0.9
      );
      await press('Stop');
      await press('Compare by ear');
      await expect(recap).toContainText('Levels matched');
      await expect(recap).not.toContainText('was your reference');
      await expect(recap.locator('.va-recap__numbers')).toHaveCount(0);
      const same = recap.getByRole('button', { name: 'About the same' });
      await expect(same).toBeDisabled();
      const playA = recap.getByRole('button', { name: 'Play Clip A' });
      const playB = recap.getByRole('button', { name: 'Play Clip B' });
      await expect(playA).toBeFocused();
      await playA.press('Enter');
      await expect(playA).toHaveAttribute('aria-disabled', 'true');
      await expect(playB).toHaveAttribute('aria-disabled', 'true');
      await expect(playA).toBeFocused();
      await expect(playA).toBeEnabled({ timeout: 15000 });
      await expect(playA).toBeFocused();
      await expect(same).toBeDisabled();
      await playB.click();
      await expect(recap).toContainText('Playing Clip B');
      await expect(same).toBeEnabled({ timeout: 15000 });
      await same.click();
      await expect(recap).toContainText(
        (width === 390 ? 'Clip A' : 'Clip B') + ' was your reference'
      );
      await expect(same).toHaveCount(0);
      await expect(recap.locator('.va-recap__numbers')).toHaveCount(0);
      await recap.getByRole('radio').nth(2).click();
      await expect(recap).toContainText('Pitch range (5th–95th percentile)');
      await expect(recap).toContainText('sibilant brightness');
      await expect(recap.getByRole('radio').nth(2)).toBeChecked();
      await expect(recap.getByRole('radio').first()).toHaveAttribute('aria-disabled', 'true');
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(width);
    }
  );
}

test('Blind listening warns before playing a reference below −55 dBFS', async ({
  page,
  browserName,
}) => {
  test.skip(browserName !== 'chromium', 'Uses file-backed microphone capture');
  // The same speech at approximately −61 dBFS still decodes normally.
  const buffer = readFileSync(speech);
  for (let i = 44; i < buffer.length; i += 2) buffer.writeInt16LE(buffer.readInt16LE(i) / 128, i);
  const origin = process.env.E2E_ORIGIN;
  await restoreBackup(page, origin, savedPractice(buffer));
  await page.goto(origin + '#practice');
  await chooseTakeSetting(page, 'Feedback', 'Blind');
  await startPracticeTake(page);
  await takeLogged(page);
  await page.getByRole('button', { name: 'Stop', exact: true }).click();
  await page.getByRole('button', { name: 'Compare by ear' }).click();
  const recap = page.getByRole('region', { name: 'Take recap' });
  await expect(recap).toContainText('Original levels. Volume may differ.');
  await expect(recap.getByRole('button', { name: 'About the same' })).toBeDisabled();
  await recap.getByRole('button', { name: 'Skip comparison' }).click();
  await expect(recap).not.toContainText('was your reference');
});

test('installed Practice plays a previously saved take without opening a reading', async ({
  page,
  browserName,
}) => {
  test.skip(browserName !== 'chromium', 'Uses file-backed microphone capture');
  test.setTimeout(90000);
  const app = await startInstalledApp();
  try {
    await page.goto(app.origin + '#practice');
    const press = (name) => page.getByRole('button', { name, exact: true }).click();
    await startPracticeTake(page);
    await takeLogged(page, 3.5);
    await press('Stop');
    await press('Save and analyze');
    await expect(page.getByText('The full reading is ready')).toBeVisible({ timeout: 30000 });
    await chooseTakeSetting(page, 'Feedback', 'Blind');
    await press('Start');
    await takeLogged(page);
    await press('Stop');
    await press('Compare by ear');
    const recap = page.getByRole('region', { name: 'Take recap' });
    await expect(recap).toContainText('Levels matched');
    await press('Play Clip B');
    await press('Play Clip A');
    await press('Clip B');
    await expect(recap).toContainText('You chose “Clip B”');
    await expect(recap.locator('.va-recap__numbers')).toHaveCount(0);
    await press('Skip to the numbers');
    await expect(recap).toContainText('Middle half of pitch');
  } finally {
    await app.close();
  }
});
