import { expect, test } from '../fixtures.mjs';
import { packageUnused } from '../releases.mjs';
import {
  SPEECH_WAV,
  analyze,
  libraryRows,
  openSettings,
  repeatedSpeech,
  runtimePackage,
  upload,
} from './studio.mjs';

test('both tabs list saved sessions without taking a package lease', async ({ context }) => {
  const { runtimeId } = await (await fetch(`${process.env.E2E_ORIGIN}/release.json`)).json();
  const analyzing = await context.newPage();
  await analyzing.goto(process.env.E2E_ORIGIN);
  await analyze(analyzing, SPEECH_WAV);
  const other = await context.newPage();
  await other.goto(process.env.E2E_ORIGIN);
  await openSettings(other);
  await expect(runtimePackage(other).getByRole('status')).toHaveText('Ready to install');
  await upload(analyzing, repeatedSpeech(6));
  expect(await packageUnused(other, runtimeId)).toBe(true);
  // The other tab shows Studio while the analysis runs, and lists the session when it is saved.
  await other.evaluate(() => {
    location.hash = '#recordings';
  });
  await expect(libraryRows(other)).toHaveCount(1);
  await expect(libraryRows(analyzing)).toHaveCount(2, { timeout: 240_000 });
  await expect.poll(() => packageUnused(other, runtimeId)).toBe(true);
  await expect(libraryRows(other)).toHaveCount(2);
  await expect(libraryRows(other).filter({ hasText: 'repeated-speech' })).toContainText(/\d+ Hz/);
});
