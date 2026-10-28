// The installed app run from this checkout: `npm run build` writes the installed frontend bundle
// its startup check requires, then `uv run --extra web vocal-analyzer serve` listens on a free
// port with its data and config folders in a new temporary directory.
import { spawn, spawnSync } from 'node:child_process';
import { mkdtemp, rm } from 'node:fs/promises';
import { createServer } from 'node:net';
import { tmpdir } from 'node:os';
import { resolve } from 'node:path';

const ROOT = resolve(import.meta.dirname, '../..');

const freePort = () => new Promise((done, fail) => {
  const probe = createServer().once('error', fail).listen(0, '127.0.0.1', () => {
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
    await new Promise(next => setTimeout(next, 250));
  }
  throw new Error('The installed app did not start within 90 s');
}

let built = false;

// Starts the installed app on new folders, building the frontend the first time in this worker;
// `close()` stops it and removes its folders.
export async function startInstalledApp() {
  if (!built) {
    const build = spawnSync('npm', ['run', 'build'], { cwd: ROOT, encoding: 'utf8' });
    if (build.status !== 0) throw new Error(`The installed frontend build failed:\n${build.stderr}`);
    built = true;
  }
  const folders = await mkdtemp(resolve(tmpdir(), 'vocal-installed-'));
  const port = await freePort();
  const origin = `http://127.0.0.1:${port}`;
  const server = spawn('uv', ['run', '--extra', 'web', 'vocal-analyzer', 'serve', '--host', '127.0.0.1', '--port', String(port), '--no-open'], {
    cwd: ROOT,
    env: { ...process.env, VOCAL_ANALYZER_DATA_DIR: resolve(folders, 'data'), VOCAL_ANALYZER_CONFIG_DIR: resolve(folders, 'config') },
    stdio: 'ignore',
  });
  await untilServing(origin, server);
  return {
    origin,
    async close() {
      server.kill();
      await rm(folders, { recursive: true, force: true });
    },
  };
}
