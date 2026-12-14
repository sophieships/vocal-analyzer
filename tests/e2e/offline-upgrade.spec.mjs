import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { mkdtemp, readFile, symlink } from 'node:fs/promises';
import { resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
import { expect, skipFirstRun, test } from './fixtures.mjs';
import { ROOT } from './release-fixture.mjs';
import {
  applicationCaches,
  openInstalledApplication,
  readRelease,
  site,
  update,
} from './releases.mjs';
import {
  SPEECH_MP3,
  SPEECH_WAV,
  expectPlayback,
  libraryRows,
  medianPitch,
  recordPlayback,
  upload,
} from './runtime/studio.mjs';
import { SPEECH_REPORT, storedAudio, storedSessions } from './seed.mjs';

// The December 2 application with IndexedDB v6 wrote the same report in the job
// and the session. Use its own writer, worker and installer with its fixture analyzer.
async function previousRelease() {
  const work = await mkdtemp(resolve(process.env.E2E_WORK_DIR, 'upgrade-'));
  const source = resolve(work, 'source');
  const archive = resolve(work, 'source.tar');
  execFileSync(
    'git',
    [
      'archive',
      '--prefix=source/',
      '--output',
      archive,
      (await readFile(new URL('./v6-revision.txt', import.meta.url), 'utf8')).trim(),
      'DATA-NOTICES.md',
      'package.json',
      'tsconfig.json',
      'vite.config.ts',
      'src/vocal_analyzer/web/static',
      'web/app',
      'web/ui-src',
      'web/vocal-core',
      'web/deploy',
      'tests/e2e/release-fixture.mjs',
      'tests/e2e/releases.mjs',
    ],
    { cwd: ROOT, env: { ...process.env, GIT_NO_LAZY_FETCH: '1' } }
  );
  execFileSync('tar', ['-xf', archive, '-C', work]);
  // Resolve installed packages from the parent so Vite has a private build cache.
  await symlink(resolve(ROOT, 'node_modules'), resolve(work, 'node_modules'), 'dir');
  const fixture = (name) => import(pathToFileURL(resolve(source, 'tests/e2e', name)).href);
  const { buildBrowserApp } = await fixture('release-fixture.mjs');
  const previous = await fixture('releases.mjs');
  const app = resolve(work, 'app');
  buildBrowserApp(app);
  return previous.assembleRelease(
    { runtimeId: 'v6', pyodide: true, analysis: SPEECH_REPORT },
    { app }
  );
}

const storeVersion = (page) =>
  page.evaluate(
    async () => (await indexedDB.databases()).find(({ name }) => name === 'vocal-analyzer')?.version
  );

if (process.env.VOCAL_ANALYZER_RUN_UPGRADE === '1') {
  test('a recording saved in the version-6 store reopens offline after the WebAssembly update', async ({
    browser,
    browserName,
    headless,
  }) => {
    test.setTimeout(120_000);
    const first = await previousRelease();
    const second = await readRelease(process.env.E2E_RELEASE_DIR);
    // A temporary persistent profile gives WebKit access to the origin private file system.
    const context =
      browserName === 'webkit'
        ? await browser
            .browserType()
            .launchPersistentContext('', { headless, reducedMotion: 'reduce' })
        : await browser.newContext({ reducedMotion: 'reduce' });
    const server = await site(first);
    try {
      await context.addInitScript(skipFirstRun);
      const page = await context.newPage();
      await openInstalledApplication(page, server.url);
      await upload(page, SPEECH_WAV);
      await page
        .getByRole('dialog', { name: 'Download the analyzer once?' })
        .getByRole('button', { name: 'Download and continue' })
        .click();
      await expect(libraryRows(page)).toHaveCount(1);
      expect(await medianPitch(page)).toBe(189);
      expect(await storeVersion(page)).toBe(6);
      expect(await applicationCaches(page)).toContain('vocal-package-v1:v6');
      const [saved] = await storedSessions(page);
      expect(saved.session.result.provenance.runtime.runtime_manifest_sha256).toBe(
        first.release.runtimeManifestSha256
      );
      const audio = await storedAudio(page);
      expect(audio.sha256).toBe(
        createHash('sha256')
          .update(await readFile(SPEECH_WAV))
          .digest('hex')
      );

      const next = await update(context, page, server, second);
      await next.close();
      await server.close();
      await recordPlayback(context);
      const offline = await context.newPage();
      await openInstalledApplication(offline, server.url + '#recordings');
      await expect(libraryRows(offline)).toHaveCount(1);
      expect(await storeVersion(offline)).toBeGreaterThan(6);
      await expect
        .poll(() => applicationCaches(offline))
        .toEqual([`vocal-shell-v2:${second.shell.version}`]);
      expect(await medianPitch(offline)).toBe(189);
      expect((await storedSessions(offline)).map((row) => row.session)).toEqual([saved.session]);
      expect(await storedAudio(offline)).toEqual(audio);
      await expectPlayback(offline);

      await upload(offline, SPEECH_MP3);
      await expect(libraryRows(offline)).toHaveCount(2);
      const newer = (await storedSessions(offline)).find(
        ({ session }) => session.id !== saved.session.id
      );
      expect(newer.session.result.provenance.runtime.application_sha256).toBe(
        second.release.releaseId
      );
      await offline.goto(
        server.url + '#recordings/' + saved.session.id + '/vs/' + newer.session.id
      );
      const note = offline
        .locator('#studio-compare .va-compare__method')
        .filter({ hasText: 'Pitch range now measures' });
      await expect(note.getByText('Method changed')).toBeVisible();
      await expect(
        note.getByRole('button', { name: /^Re-analyze .* the same way$/ })
      ).toBeEnabled();
    } finally {
      await Promise.all([server.close(), context.close()]);
    }
  });
}
