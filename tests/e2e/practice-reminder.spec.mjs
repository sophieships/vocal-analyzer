// The Settings practice reminder downloads a calendar event in the browser's own
// time zone. Runs against the assembled browser release (see README.md). Settings shows its
// controls only once it has read the saved settings, which needs the origin private file system.
import { readFile } from 'node:fs/promises';
import { expect, test } from './fixtures.mjs';
import { skipWithoutFileSystem } from './seed.mjs';

test.use({ baseURL: process.env.E2E_ORIGIN, timezoneId: 'America/New_York' });

test('a weekly practice reminder downloads as a recurring event at the chosen time', async ({
  page,
}) => {
  await skipWithoutFileSystem(page);
  // Wednesday 14 October 2026, 09:00 in New York; the next Friday is the 16th.
  await page.clock.setFixedTime(new Date('2026-10-14T13:00:00Z'));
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
  expect(ics).toContain('\r\nDTSTART;TZID=America/New_York:20261016T073000\r\n');
  expect(ics).toContain('\r\nRRULE:FREQ=WEEKLY;BYDAY=FR\r\n');
  await expect(
    page.getByRole('status').filter({ hasText: 'Open the downloaded file' })
  ).toBeVisible();
});

test('at tablet width and 200% text the reminder controls stay inside the page', async ({
  page,
}) => {
  await skipWithoutFileSystem(page);
  await page.setViewportSize({ width: 768, height: 900 });
  await page.goto('/#settings');
  await page.addStyleTag({ content: ':root { font-size: 200% !important; }' });
  await page.getByRole('combobox', { name: 'Reminder frequency' }).selectOption('weekly');
  const controls = [
    page.getByRole('combobox', { name: 'Reminder frequency' }),
    page.getByRole('combobox', { name: 'Reminder day' }),
    page.getByLabel('Reminder time'),
    page.getByRole('button', { name: 'Add a practice reminder' }),
  ];
  for (const control of controls) {
    await expect(control).toBeVisible();
    const box = await control.boundingBox();
    expect(box.x + box.width).toBeLessThanOrEqual(768);
  }
});
