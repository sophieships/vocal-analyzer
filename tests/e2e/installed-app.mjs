// The installed app run from this checkout: buildInstalledFrontend writes the installed frontend
// bundle its startup check requires, then `uv run --extra web vocal-analyzer serve` listens on a
// free port with its data and config folders in a new temporary directory (temp-root.mjs), or in
// folders the caller names. The server is tied to the calling process (tied-process.mjs), so it
// stops even when that process is killed before `close()` runs.
import { spawnSync } from 'node:child_process';
import { mkdtemp } from 'node:fs/promises';
import { createServer } from 'node:net';
import { resolve } from 'node:path';
import { tempRoot } from './temp-root.mjs';
import { spawnTied } from './tied-process.mjs';

const ROOT = resolve(import.meta.dirname, '../..');

const freePort = () =>
  new Promise((done, fail) => {
    const probe = createServer()
      .once('error', fail)
      .listen(0, '127.0.0.1', () => {
        const { port } = probe.address();
        probe.close(() => done(port));
      });
  });

async function untilServing(origin, child) {
  const deadline = Date.now() + 90_000;
  while (Date.now() < deadline) {
    if (child.exitCode !== null) throw new Error(`The installed app exited with ${child.exitCode}`);
    const answer = await fetch(`${origin}/api/v1/config`).catch(() => null);
    if (answer?.ok) return;
    await new Promise((next) => setTimeout(next, 250));
  }
  throw new Error('The installed app did not start within 90 s');
}

// Builds the installed frontend bundle (`npm run build`), once per run before any installed app
// starts: the build empties the bundle's folder first, so a build while another process's
// installed app is serving takes its pages away (global-setup.mjs).
export function buildInstalledFrontend() {
  const build = spawnSync('npm', ['run', 'build'], { cwd: ROOT, encoding: 'utf8' });
  if (build.status !== 0) throw new Error(`The installed frontend build failed:\n${build.stderr}`);
}

// Starts the installed app from the bundle buildInstalledFrontend wrote. With no `dataDir` and
// `configDir` it serves new temporary folders, which `close()` removes; folders the caller names
// stay where they are. `close()` resolves once the server has exited.
export async function startInstalledApp({ dataDir, configDir } = {}) {
  const folders = dataDir ? null : await mkdtemp(resolve(tempRoot(), 'vocal-installed-'));
  const port = await freePort();
  const origin = `http://127.0.0.1:${port}`;
  const { child: server, stop } = spawnTied(
    'uv',
    [
      'run',
      '--extra',
      'web',
      'vocal-analyzer',
      'serve',
      '--host',
      '127.0.0.1',
      '--port',
      String(port),
      '--no-open',
    ],
    {
      cwd: ROOT,
      env: {
        ...process.env,
        VOCAL_ANALYZER_DATA_DIR: dataDir ?? resolve(folders, 'data'),
        VOCAL_ANALYZER_CONFIG_DIR: configDir ?? resolve(folders, 'config'),
      },
      removeAfter: folders,
    }
  );
  try {
    await untilServing(origin, server);
  } catch (error) {
    await stop();
    throw error;
  }
  return { origin, close: stop };
}
