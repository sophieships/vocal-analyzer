// Builds the real application and help pages in browser mode, assembles them with a fixture runtime,
// and serves the release with Pages semantics for the whole run.
//
// The acoustic runtime configuration (runtime/playwright.config.mjs) sets the metadata
// `acousticRuntime` and needs a real runtime: either E2E_RUNTIME_DIR, a runtime distribution
// that is assembled with this build, or E2E_RELEASE, an assembled release that is served as it
// is and whose application, docs and runtime are extracted for the releases that tests assemble.
import { copyFile, mkdtemp, rm } from 'node:fs/promises';
import { resolve } from 'node:path';
import { startPreview } from '../../web/deploy/preview.mjs';
import { buildInstalledFrontend } from './installed-app.mjs';
import {
  assemble,
  buildBrowserApp,
  buildBrowserDocs,
  extractReleaseInputs,
  writeRuntimeFixture,
  writeSpeakerPackageFixture,
} from './release-fixture.mjs';
import { tempRoot } from './temp-root.mjs';

async function assembleRelease(directory, runtime) {
  const paths = {
    app: resolve(directory, 'app'),
    runtime: runtime ?? resolve(directory, 'runtime'),
    docs: resolve(directory, 'docs'),
    speaker: resolve(directory, 'speaker'),
    output: resolve(directory, 'release'),
  };
  buildBrowserApp(paths.app);
  for (const worker of ['acoustic-worker', 'speaker-worker']) {
    await copyFile(
      resolve(import.meta.dirname, 'pyodide-policy-probe.js'),
      resolve(paths.app, `assets/${worker}/pyodide-policy-probe.js`)
    );
  }
  if (!runtime) await writeRuntimeFixture(paths.runtime);
  await writeSpeakerPackageFixture(paths.speaker, { runnable: true });
  buildBrowserDocs(paths.docs);
  const assembled = assemble(paths);
  if (assembled.status !== 0) throw new Error(`Release assembly failed:\n${assembled.stderr}`);
  return paths;
}

export default async function globalSetup(config) {
  const { E2E_RELEASE: release, E2E_RUNTIME_DIR: runtime } = process.env;
  if (config.metadata.acousticRuntime && !release && !runtime) {
    throw new Error(
      'The acoustic runtime tests need E2E_RUNTIME_DIR (a runtime distribution) or E2E_RELEASE (an assembled release)'
    );
  }
  // The installed app's specs run in parallel workers, so its bundle is built here, once.
  if (!config.metadata.acousticRuntime) buildInstalledFrontend();
  const directory = await mkdtemp(resolve(tempRoot(), 'vocal-e2e-'));
  let paths;
  if (!config.metadata.acousticRuntime) paths = await assembleRelease(directory);
  else if (release)
    paths = { output: resolve(release), ...(await extractReleaseInputs(release, directory)) };
  else paths = await assembleRelease(directory, resolve(runtime));
  const preview = await startPreview({ dir: paths.output });
  process.env.E2E_ORIGIN = preview.url;
  process.env.E2E_RELEASE_DIR = paths.output;
  // Tests that deploy further releases assemble them from the same build, docs and runtime.
  process.env.E2E_APP_DIR = paths.app;
  process.env.E2E_DOCS_DIR = paths.docs;
  process.env.E2E_RUNTIME_SOURCE_DIR = paths.runtime;
  process.env.E2E_WORK_DIR = directory;
  return async () => {
    await preview.close();
    await rm(directory, { recursive: true, force: true });
  };
}
