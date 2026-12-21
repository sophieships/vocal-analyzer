import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { writeFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import { readJson } from '../../../web/deploy/release.mjs';
import { workerIdentity } from '../../../web/deploy/worker-evidence.mjs';
import { expect, skipFirstRun, test } from '../fixtures.mjs';
import { ROOT } from '../release-fixture.mjs';
import { openInstalledApplication, site } from '../releases.mjs';
import { storedAudio, storedSessions } from '../seed.mjs';
import { SPEECH_WAV, analyze, libraryRows, medianPitch } from './studio.mjs';

test('the packaged worker saves the native report and reopens it offline', async ({
  browser,
  browserName,
  headless,
}) => {
  const dir = process.env.E2E_RELEASE_DIR;
  const release = await readJson(resolve(dir, 'release.json'));
  const identity = await workerIdentity(release, await readJson(resolve(dir, 'delivery.json')));
  const { report: native } = JSON.parse(
    execFileSync(
      'uv',
      ['run', '--no-sync', 'python', 'tests/e2e/runtime/native_report.py', SPEECH_WAV],
      {
        cwd: ROOT,
        env: {
          ...process.env,
          PYTHONPATH: resolve(ROOT, 'web/browser-runtime'),
        },
        maxBuffer: 8 * 1024 * 1024,
      }
    )
  );
  const context =
    browserName === 'webkit'
      ? await browser
          .browserType()
          .launchPersistentContext('', { headless, reducedMotion: 'reduce' })
      : await browser.newContext({ reducedMotion: 'reduce' });
  const server = await site({ dir });
  try {
    await context.addInitScript(skipFirstRun);
    const page = await context.newPage();
    await openInstalledApplication(page, server.url);
    const hz = await analyze(page, SPEECH_WAV);
    // A stopped origin also cuts off network requests made by the service worker.
    await server.close();
    await page.reload();
    await page.evaluate(() => {
      location.hash = '#recordings';
    });
    await expect(libraryRows(page)).toHaveCount(1);
    expect(await medianPitch(page)).toBe(hz);
    expect((await storedAudio(page)).sha256).toBe(identity.fixture);
    const rows = await storedSessions(page);
    expect(rows).toHaveLength(1);
    const saved = rows[0].session.result;
    assert.deepEqual(saved.provenance.runtime, {
      kind: 'browser',
      runtime_id: 'vocal-core-wasm',
      application_sha256: identity.application,
      runtime_manifest_sha256: identity.wasm,
    });
    // ADR 0007 permits only the analysis time and host identity to differ.
    for (const report of [saved, native]) {
      delete report.analysis.timestamp;
      delete report.provenance.runtime;
    }
    assert.deepEqual(saved, native);
  } finally {
    await context.close();
    await server.close();
  }
  const output = process.env.WORKER_EVIDENCE;
  if (output) {
    const evidence = {
      engine: browserName,
      version: browser.version(),
      identity,
      passed: true,
    };
    await writeFile(resolve(output, browserName + '.json'), JSON.stringify(evidence), {
      flag: 'wx',
    });
  }
});
