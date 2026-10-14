// The Settings practice reminder downloads a calendar event in the browser's own
// time zone. Runs against the assembled browser release (see README.md).
import { readFile } from 'node:fs/promises';
import { expect, test } from '@playwright/test';

test.use({ baseURL: process.env.E2E_ORIGIN, timezoneId: 'America/New_York' });

test('a weekly practice reminder downloads as a recurring event at the chosen time', async ({ page }) => {
  await page.goto('/#settings');
  await page.getByRole('combobox', { name: 'Reminder frequency' }).selectOption('weekly');
  await page.getByRole('combobox', { name: 'Reminder day' }).selectOption('Friday');
  await page.getByLabel('Reminder time').fill('07:30');
  const downloading = page.waitForEvent('download');
  await page.getByRole('button', { name: 'Add a practice reminder' }).click();
  const download = await downloading;

  expect(download.suggestedFilename()).toBe('practice-reminder.ics');
  const ics = await readFile(await download.path(), 'utf8');
  expect(ics).toContain('\r\nTZID:America/New_York\r\n');
  expect(ics).toMatch(/\r\nDTSTART;TZID=America\/New_York:\d{8}T073000\r\n/);
  expect(ics).toContain('\r\nRRULE:FREQ=WEEKLY;BYDAY=FR\r\n');
  await expect(page.getByRole('status').filter({ hasText: 'Open the downloaded file' })).toBeVisible();
});
