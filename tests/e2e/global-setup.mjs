// Builds the real application in browser mode, assembles it with fixture runtime and docs,
// and serves the release with Pages semantics for the whole run.
import { copyFile, mkdtemp, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { resolve } from 'node:path';
import { startPreview } from '../../web/deploy/preview.mjs';
import { assemble, buildBrowserApp, writeDocsFixture, writeRuntimeFixture } from './release-fixture.mjs';

export default async function globalSetup() {
  const directory = await mkdtemp(resolve(tmpdir(), 'vocal-e2e-'));
  const paths = { app: resolve(directory, 'app'), runtime: resolve(directory, 'runtime'), docs: resolve(directory, 'docs'), output: resolve(directory, 'release') };
  buildBrowserApp(paths.app);
  await copyFile(resolve(import.meta.dirname, 'pyodide-policy-probe.js'), resolve(paths.app, 'assets/pyodide-worker/pyodide-policy-probe.js'));
  await writeRuntimeFixture(paths.runtime);
  await writeDocsFixture(paths.docs);
  const assembled = assemble(paths);
  if (assembled.status !== 0) throw new Error(`Release assembly failed:\n${assembled.stderr}`);
  const preview = await startPreview({ dir: paths.output });
  process.env.E2E_ORIGIN = preview.url;
  process.env.E2E_RELEASE_DIR = paths.output;
  // Tests that deploy further releases assemble them from the same build and docs.
  process.env.E2E_APP_DIR = paths.app;
  process.env.E2E_DOCS_DIR = paths.docs;
  process.env.E2E_WORK_DIR = directory;
  return async () => {
    await preview.close();
    await rm(directory, { recursive: true, force: true });
  };
}
