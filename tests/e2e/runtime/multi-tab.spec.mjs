// Two tabs of the application share one store and one runtime package. While one tab analyzes
// with the runtime, the other cannot remove it (packages/README.md); the saved session is then
// listed in both tabs without a reload.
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

test('a tab cannot remove the runtime while another tab analyzes with it, and both tabs list the saved session', async ({
  context,
}) => {
  const { runtimeId } = await (await fetch(`${process.env.E2E_ORIGIN}/release.json`)).json();
  const analyzing = await context.newPage();
  await analyzing.goto(process.env.E2E_ORIGIN);
  // The first analysis installs the runtime.
  await analyze(analyzing, SPEECH_WAV);
  const other = await context.newPage();
  await other.goto(process.env.E2E_ORIGIN);
  await openSettings(other);
  const runtime = runtimePackage(other);
  await expect(runtime.getByRole('status')).toHaveText(/^Installed\. /);
  // Twenty seconds of speech keep the analysis, and its hold on the runtime, running while the other tab acts.
  await upload(analyzing, repeatedSpeech(6));
  await expect.poll(() => packageUnused(other, runtimeId)).toBe(false);
  await runtime.getByRole('button', { name: 'Remove', exact: true }).click();
  await expect(runtime.getByRole('status')).toHaveText(
    /^It is in use by an analysis, a live recording or a download in this tab or another Vocal Analyzer tab\./
  );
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
