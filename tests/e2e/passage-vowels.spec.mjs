import { readFileSync } from 'node:fs';
import { expect, test } from './fixtures.mjs';
import { backupFile, restoreBackup, skipWithoutFileSystem, SPEECH_REPORT } from './seed.mjs';

test('restored readings show a matched vowel comparison without the analyzer', async ({ page }) => {
  const origin = process.env.E2E_ORIGIN;
  await skipWithoutFileSystem(page, origin);
  const { config } = JSON.parse(
    readFileSync(new URL('../../web/app/application/catalog.json', import.meta.url), 'utf8')
  );
  const settings = [
    { key: 'app-config', value: { ...config, goal_profile_chosen: true, goal_set_at: 1 } },
  ];
  const sessions = [4, 2, 3, 1].map((day) => ({
    id: `take-${day}`,
    filename: `take-${day}.wav`,
    label: null,
    has_audio: true,
    timestamp: `2026-10-0${day}T00:00:00Z`,
    result: {
      ...SPEECH_REPORT,
      reading_vowels: {
        goal_profile: config.goal_profile,
        token_count: 7,
        passage_id: 'standard',
        max_formant_hz: 4500,
        formant_mode: 'both',
        optimize_formant_ceiling: false,
        method_versions: { formants: '4', reading_vowels: '2', ctc_wav2vec2: '2' },
        vowels: {
          AE1: day === 4 ? [550, 1650, 2750] : [500, 1500, 2500],
          IY1: [300, 2100, 2800],
          OW1: [460, 1100, 2500],
        },
      },
    },
  }));
  await restoreBackup(page, origin, backupFile(sessions, { audio: true, settings }));
  await page.goto(`${origin}#recordings/take-4`);
  await page.getByRole('button', { name: 'All measurements', exact: true }).click();
  const panel = page.getByRole('region', { name: 'All measurements' });
  await expect(panel.getByRole('heading', { name: 'Your vowel baseline' })).toBeVisible();
  await expect(panel.getByText('Average across matched vowels · +3.2%')).toBeVisible();
  const cat = panel.getByRole('listitem').filter({ hasText: 'AE1 /æ/ (“cat”)' });
  await expect(cat).toContainText('+10.0%');
  await expect(cat).toContainText('500 · 1500 · 2500');
  await expect(cat).toContainText('550 · 1650 · 2750');
  await expect(panel.getByText('Within baseline variation', { exact: true })).toHaveCount(2);
});
