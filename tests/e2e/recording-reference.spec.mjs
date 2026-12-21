import { readFileSync } from 'node:fs';
import { expect, test } from './fixtures.mjs';
import { startInstalledApp } from './installed-app.mjs';
import { backupFile, restoreBackup, SPEECH_REPORT } from './seed.mjs';

test.use({ timezoneId: 'UTC' });

// The oldest reading used a custom passage. The two later readings used Standard.
function readings() {
  const context = JSON.parse(
    readFileSync(new URL('../fixtures/web/take_context.json', import.meta.url))
  );
  context.exercise.id = 'phrase-read';
  context.supplied.passage_id = 'custom-1c8da3d098163095';
  const sessions = [1, 2, 3].map((day) => ({
    id: 'take-' + day,
    filename: `take-${day}.wav`,
    label: 'take-' + day,
    record_id: day === 1 ? context.record_id : 'e5717a7e-0000-4000-8000-00000000000' + day,
    timestamp: `2026-10-0${day}T12:00:00.000Z`,
    has_audio: true,
    result: SPEECH_REPORT,
  }));
  const settings = sessions.map(({ record_id, timestamp }) => ({
    key: 'practice-record:' + record_id,
    value: {
      id: record_id,
      timestamp,
      duration_seconds: 4,
      exercise_id: 'phrase-read',
      context: record_id === context.record_id ? context : null,
      exercise: 'Read a passage',
      exercise_adherence: null,
      median_pitch_hz: 190,
      median_dispersion_hz: null,
      dispersion_estimator: null,
      percent_in_target: null,
      target_low: null,
      target_high: null,
      feedback_mode: 'guide',
      session_id: null,
      self_rating: null,
      plan_id: null,
      stage_kind: null,
    },
  }));
  return backupFile(sessions, { audio: true, settings });
}

for (const build of ['browser', 'installed']) {
  test(`${build} keeps comparisons chronological and references specific to each goal`, async ({
    page,
    browserName,
  }) => {
    test.skip(browserName !== 'chromium', 'Checks both storage adapters in one browser.');
    test.setTimeout(90_000);
    page.setDefaultTimeout(8_000);
    const app = build === 'installed' ? await startInstalledApp() : null;
    try {
      const origin = app?.origin ?? process.env.E2E_ORIGIN;
      if (app) {
        const restored = await page.request.post(origin + '/api/v1/backup/restore', {
          multipart: { file: readings() },
        });
        await expect(restored).toBeOK();
        await page.goto(origin + '#settings');
      } else await restoreBackup(page, origin, readings());
      const library = page.locator('#studio-library');
      const reading = (n) => page.goto(origin + '#recordings/take-' + n);
      const row = (n) => library.locator(`[data-session-id="take-${n}"]`);
      const press = (name) => page.getByRole('button', { name, exact: true }).click();
      const chooseGoal = async (name) => {
        await page.goto(origin + '#settings');
        await page.getByRole('radio', { name, exact: true }).click();
        await expect(
          page.locator('.va-settings-profile .va-settings__section-head [role="status"]')
        ).toHaveText('Saved');
      };
      await chooseGoal('Feminine reference');
      await reading(2);
      await press('More actions for take-3');
      await press('Set as reference');
      const marker = row(3).getByText('Reference', { exact: true });
      await expect(marker).toBeVisible();
      await page.reload();
      await expect(marker).toBeVisible();
      await press('Compare');
      await expect(page).toHaveURL(/#recordings\/take-2\/vs\/take-3$/);
      await expect(page.locator('#studio-compare h1')).toHaveText(
        /^Compare Oct 2(?:, 2026)? and Oct 3(?:, 2026)? \(reference\)$/
      );

      await reading(1);
      await press('Compare');
      await expect(page.getByText('Reading passages differ', { exact: true })).toBeVisible();
      await expect(row(1).getByRole('checkbox')).toBeChecked();
      await press('Cancel');
      await chooseGoal('Tracking only');
      await reading(2);
      await expect(marker).toBeHidden();
      await press('Compare');
      await expect(row(2).getByRole('checkbox')).toBeChecked();
      await row(3).getByRole('checkbox').click();
      await press('Compare');
      await expect(page.locator('#studio-compare h1')).toHaveText(
        /^Compare Oct 2(?:, 2026)? and Oct 3(?:, 2026)?$/
      );
      await chooseGoal('Feminine reference');
      await reading(2);
      await expect(marker).toBeVisible();
      await press('Delete take-3');
      const prompt = page.getByRole('dialog', { name: 'Delete this recording?' });
      await expect(prompt).toContainText('clears the reference');
      await prompt.getByRole('button', { name: 'Delete' }).click();
      await expect(row(3)).toHaveCount(0);
      await press('Compare');
      await expect(row(2).getByRole('checkbox')).toBeChecked();
    } finally {
      await app?.close();
    }
  });
}
