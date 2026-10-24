// While Practice records, the live dot pulses a mint ring: its animation grows a box-shadow and
// fades it, and the dot itself keeps its size (#980). The take runs on the fixture runtime's
// stand-in Pyodide loader (release-fixture.mjs) and a fake microphone.
import { expect, test } from '@playwright/test';
import { fakeMicrophone } from './browsers.mjs';
import { assembleRelease, site, startPracticeTake } from './releases.mjs';
import { skipWithoutFileSystem } from './seed.mjs';

test.use({ launchOptions: fakeMicrophone(), contextOptions: { reducedMotion: 'no-preference' } });

let server;
test.beforeAll(async () => { server = await site(await assembleRelease({ pyodide: true, voiced: true })); });
test.afterAll(async () => { await server?.close(); });

test('the live dot pulses a ring during a take', async ({ page }) => {
  await skipWithoutFileSystem(page, server.url);
  await startPracticeTake(page);
  await expect(page.getByText('Listening…')).toBeVisible();

  const dot = page.locator('.dot-live:not(.idle)');
  const frames = await dot.evaluate(element => element.getAnimations().flatMap(animation =>
    animation.effect.getKeyframes().map(({ offset, boxShadow, transform }) => ({ offset, boxShadow, transform }))));
  // Firefox reports offsets as single-precision floats (0.7 reads 0.699999988).
  expect(frames.map(frame => Math.round(frame.offset * 100) / 100)).toEqual([0, 0.7, 1]);
  expect(frames[1].boxShadow).toMatch(/7px/);
  expect(frames.every(frame => frame.transform === undefined)).toBe(true);
  expect(await dot.evaluate(element => element.getBoundingClientRect().width)).toBe(8);

  await page.getByRole('button', { name: 'Stop', exact: true }).click();
});
