// Practice's recap after Stop, with the live analyzer hearing a microphone that plays a steady
// 200 Hz tone (playTone in browsers.mjs). The transport names the take and holds Discard and Save in place of its circle, the recap keeps the take's numbers out until
// the rating, and the rating stays checked once the numbers show (PRACTICE-SCREENS.md §Recap).
import { expect, test } from './fixtures.mjs';
import { fakeMicrophone, playTone } from './browsers.mjs';
import { assembleRelease, site, startPracticeTake, takeLogged } from './releases.mjs';
import { skipWithoutFileSystem } from './seed.mjs';

test.use({ launchOptions: fakeMicrophone() });

let server;
test.beforeAll(async () => {
  server = await site(await assembleRelease({ pyodide: true }));
});
test.afterAll(async () => {
  await server?.close();
});
test.beforeEach(async ({ context }) => {
  await playTone(context, [[200, 1]]);
});

const transport = (page) => page.locator('#practice-view .va-transport');
const recap = (page) => page.getByRole('region', { name: 'Take recap' });
const pitch = (page) => page.locator('#practice-view .va-gauge[data-metric="pitch"]');

// Records the tone and stops once the take log holds two seconds; a take shorter than one
// second of audio is not kept.
async function recordAndStop(page) {
  await startPracticeTake(page);
  await expect(pitch(page).locator('.lg-value')).toHaveText('200');
  await takeLogged(page);
  await transport(page).getByRole('button', { name: 'Stop', exact: true }).click();
  await expect(recap(page)).toBeVisible();
}

test('on a desktop the transport names the take and holds Discard and Save; the numbers wait for the rating', async ({
  page,
}) => {
  await skipWithoutFileSystem(page, server.url);
  await page.setViewportSize({ width: 1280, height: 900 });
  await recordAndStop(page);
  await expect(transport(page).locator('.va-transport__title')).toHaveText(
    /^Free practice take, 0:0\d$/
  );
  await expect(transport(page).locator('.va-transport__caption')).toHaveText('Not saved yet.');
  await expect(transport(page).locator('.va-transport__circle')).toBeHidden();
  await expect(transport(page).getByRole('button', { name: 'Discard', exact: true })).toBeVisible();
  await expect(
    transport(page).getByRole('button', { name: 'Save and analyze', exact: true })
  ).toBeVisible();
  // Before the rating the recap shows no figure from the take.
  expect(await recap(page).innerText()).not.toMatch(/\d\s*(%|Hz)/);
  const rating = recap(page).getByRole('radiogroup');
  await rating.getByRole('radio', { name: '3 of 5', exact: true }).click();
  await expect(recap(page).getByText('Time in your band', { exact: true })).toBeVisible();
  await expect(
    recap(page).getByText('Measured when you save and analyze.', { exact: true })
  ).toBeVisible();
  await expect(
    recap(page).getByRole('heading', { name: 'Pitch through the take', exact: true })
  ).toBeVisible();
  await expect(rating.getByRole('radio', { name: '3 of 5', exact: true })).toBeChecked();
});

test('on a phone Discard and Save sit at the foot of the viewport and the take line tops the recap', async ({
  page,
}) => {
  await skipWithoutFileSystem(page, server.url);
  await page.setViewportSize({ width: 390, height: 844 });
  await recordAndStop(page);
  const actions = page.getByRole('group', { name: 'The finished take' });
  await expect(actions.getByRole('button')).toHaveText(['Discard', 'Save and analyze']);
  const bar = await transport(page).boundingBox();
  expect(bar.y + bar.height).toBe(844);
  const line = recap(page).getByText(/^Free practice take, 0:0\d$/);
  await expect(line).toBeVisible();
  const [card, top] = await Promise.all([recap(page).boundingBox(), line.boundingBox()]);
  expect(top.y).toBe(card.y);
});

// At 1920 x 1080 the recap keeps the sidebar expanded (DESIGN-SHELL.md decision 6, collapsed from
// Start until Stop), spans the page 64 px inside its margins, 16 px from the window's top and the
// transport once rated, and Pitch through the take's plot takes the card's remaining height (#1298).
test('at 1920 px the recap keeps the sidebar, spans the page and its plot takes the card height', async ({
  page,
}) => {
  await skipWithoutFileSystem(page, server.url);
  await page.setViewportSize({ width: 1920, height: 1080 });
  await startPracticeTake(page);
  await expect(pitch(page).locator('.lg-value')).toHaveText('200');
  const sidebar = page.locator('body > aside.va-sidebar');
  expect((await sidebar.boundingBox()).width).toBe(64);
  await takeLogged(page);
  await transport(page).getByRole('button', { name: 'Stop', exact: true }).click();
  await expect(recap(page)).toBeVisible();
  await expect.poll(async () => (await sidebar.boundingBox()).width).toBe(240);
  // Before the rating the card keeps its own height, well above the transport.
  const [unrated, unratedBar] = await Promise.all([
    recap(page).boundingBox(),
    transport(page).boundingBox(),
  ]);
  expect(unratedBar.y - (unrated.y + unrated.height)).toBeGreaterThan(200);
  await recap(page)
    .getByRole('radiogroup')
    .getByRole('radio', { name: '3 of 5', exact: true })
    .click();
  const plot = recap(page).locator('.va-recap__lane-plot');
  await expect(plot).toBeVisible();
  const [card, bar, lane] = await Promise.all([
    recap(page).boundingBox(),
    transport(page).boundingBox(),
    plot.boundingBox(),
  ]);
  expect(card.x).toBe(240 + 64);
  expect(card.width).toBe(1920 - 240 - 2 * 64);
  expect(card.y).toBe(16);
  expect(bar.y - (card.y + card.height)).toBe(16);
  expect(lane.height).toBeGreaterThan(300);
});
