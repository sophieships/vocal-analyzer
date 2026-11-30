// Updating from the release under test (N) to a release N+1 whose runtime has another identity:
// sessions saved with N stay, N+1 installs and analyzes with its own runtime, and N's runtime is
// removed. N+1 is assembled from the same build and runtime files, with N as its previous release.
import { expect, test } from '../fixtures.mjs';
import {
  applicationCaches,
  assembleRelease,
  installedManifestSha256,
  openInstalledApplication,
  readRelease,
  site,
  update,
} from '../releases.mjs';
import { SPEECH_MP3, SPEECH_WAV, analyze, expectSpeechMedian, libraryRows } from './studio.mjs';

test('after the update from release N to N+1, saved sessions stay and N+1 analyzes with its own runtime', async ({
  context,
  page,
}) => {
  const first = await readRelease(process.env.E2E_RELEASE_DIR);
  const second = await assembleRelease(
    { runtimeId: `${first.release.runtimeId}-next` },
    { runtimeSource: process.env.E2E_RUNTIME_SOURCE_DIR, previous: first.dir }
  );
  const server = await site(first);
  try {
    await openInstalledApplication(page, server.url);
    expectSpeechMedian(await analyze(page, SPEECH_WAV));
    await expect
      .poll(() => installedManifestSha256(page, first.release.runtimeId))
      .toBe(first.release.runtimeManifestSha256);
    const next = await update(context, page, server, second);
    await next.evaluate(() => {
      location.hash = '#recordings';
    });
    await expect(libraryRows(next)).toHaveCount(1);
    expectSpeechMedian(await analyze(next, SPEECH_MP3));
    await expect(libraryRows(next)).toHaveCount(2);
    expect(await installedManifestSha256(next, second.release.runtimeId)).toBe(
      second.release.runtimeManifestSha256
    );
    await expect
      .poll(() => applicationCaches(next))
      .toEqual([
        `vocal-package-v1:${second.release.runtimeId}`,
        `vocal-shell-v2:${second.shell.version}`,
      ]);
  } finally {
    await server.close();
  }
});
