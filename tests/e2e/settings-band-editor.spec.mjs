// The Settings band editor (SETTINGS.md "Targets") on a 390 x 844 phone at 100 and 200% text:
// every handle is at least 44 x 44 px to press, the page does not scroll sideways, arrow keys
// step a handle by one and Shift by ten, a drag moves a handle to where it is released, and each
// edit says Saved beside it and is still there after a reload. jsdom covers the save statuses and
// the patches (tests/test_web/test_settings_profile_bands_dom.py); this covers layout and the pointer.
import { expect, test } from './fixtures.mjs';
import { skipWithoutFileSystem } from './seed.mjs';

test.use({ viewport: { width: 390, height: 844 } });

const editor = (page, metric) => page.locator(`.va-band-editor[data-metric="${metric}"]`);

async function openSettings(page, size) {
  // The browser build keeps its settings in the origin private file system; without it Settings
  // says it could not load them.
  await skipWithoutFileSystem(page, process.env.E2E_ORIGIN);
  await page.goto(`${process.env.E2E_ORIGIN}/#settings`);
  await page.evaluate((size) => {
    document.documentElement.style.fontSize = `${(size / 100) * 16}px`;
  }, size);
  // A fresh profile has not chosen a goal yet, so it shows no editors until one is picked.
  await page.getByRole('radio', { name: 'Feminine reference' }).click();
  await expect(
    page.locator('.va-settings-profile .va-settings__section-head [role="status"]')
  ).toHaveText('Saved');
  await expect(page.getByRole('slider', { name: 'Pitch band, low edge' })).toBeVisible();
}

for (const size of [100, 200]) {
  test(`the band handles are 44 x 44 px and the page stays inside a 390 px phone at ${size}% text`, async ({
    page,
  }) => {
    await openSettings(page, size);
    const handles = page.getByRole('slider');
    await expect(handles).toHaveCount(6);
    for (const handle of await handles.all()) {
      const box = await handle.boundingBox();
      // Firefox reports a 44 px box as 43.99998 px, so the check allows 0.001 px.
      expect(box.width).toBeGreaterThanOrEqual(43.999);
      expect(box.height).toBeGreaterThanOrEqual(43.999);
    }
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth
    );
    expect(overflow).toBe(0);
  });

  test(`arrow keys step a band handle and the band saves at ${size}% text`, async ({ page }) => {
    await openSettings(page, size);
    const low = page.getByRole('slider', { name: 'Pitch band, low edge' });
    await expect(low).toHaveAttribute('aria-valuenow', '165');
    await low.focus();
    await page.keyboard.press('ArrowRight');
    await expect(low).toHaveAttribute('aria-valuenow', '166');
    await page.keyboard.press('Shift+ArrowRight');
    await expect(low).toHaveAttribute('aria-valuenow', '176');
    await expect(editor(page, 'pitch').getByRole('status')).toHaveText('Saved');
    await expect(
      editor(page, 'pitch').getByRole('spinbutton', { name: 'Pitch band, low edge' })
    ).toHaveValue('176');
    await expect(page.getByRole('slider', { name: 'Pitch band, low edge' })).toBeFocused();

    await page.reload();
    await expect(page.getByRole('slider', { name: 'Pitch band, low edge' })).toHaveAttribute(
      'aria-valuenow',
      '176'
    );
    await expect(editor(page, 'pitch').locator('.va-caption')).toHaveText(
      'Custom, from your reference profile.'
    );
  });

  test(`dragging a band handle moves that edge to where it is released at ${size}% text`, async ({
    page,
  }) => {
    await openSettings(page, size);
    const high = page.getByRole('slider', { name: 'Pitch band, high edge' });
    // The mouse acts only inside the viewport, and at 200% text the editor starts below it.
    await high.scrollIntoViewIfNeeded();
    const handle = await high.boundingBox();
    const track = await editor(page, 'pitch').locator('.bs-track').boundingBox();
    // The pitch scale runs 80-320 Hz across the track; 300 Hz is 220/240 of the way along.
    const target = track.x + track.width * (220 / 240);
    await page.mouse.move(handle.x + handle.width / 2, handle.y + handle.height / 2);
    await page.mouse.down();
    await page.mouse.move(target, handle.y + handle.height / 2, { steps: 8 });
    await page.mouse.up();
    const now = Number(await high.getAttribute('aria-valuenow'));
    expect(Math.abs(now - 300)).toBeLessThanOrEqual(2);
    await expect(editor(page, 'pitch').getByRole('status')).toHaveText('Saved');
    await expect(
      editor(page, 'pitch').getByRole('spinbutton', { name: 'Pitch band, high edge' })
    ).toHaveValue(String(now));
  });
}
