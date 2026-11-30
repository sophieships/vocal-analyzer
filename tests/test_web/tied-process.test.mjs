import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { existsSync } from 'node:fs';
import { mkdtemp } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { resolve } from 'node:path';
import { once } from 'node:events';
import { createInterface } from 'node:readline';
import test from 'node:test';

import { spawnTied } from '../e2e/tied-process.mjs';

const PARENT = resolve(import.meta.dirname, 'tied-process-parent.mjs');

function isRunning(pid) {
  try {
    process.kill(pid, 0);
    return true;
  } catch (error) {
    if (error.code === 'ESRCH') return false;
    throw error;
  }
}

// Polls `holds` for up to five seconds until it returns true, and returns its last answer.
async function holdsWithin5s(holds) {
  const deadline = Date.now() + 5_000;
  while (!holds() && Date.now() < deadline) await new Promise((next) => setTimeout(next, 100));
  return holds();
}

// Starts tied-process-parent.mjs with a child that sleeps `seconds`, and returns it with the pid
// and folder it printed and an iterator over the lines it prints after that.
async function startParent(seconds, options) {
  const parent = spawn(process.execPath, [PARENT, seconds], {
    stdio: ['ignore', 'pipe', 'inherit'],
    ...options,
  });
  const lines = createInterface({ input: parent.stdout })[Symbol.asyncIterator]();
  const { value } = await lines.next();
  return { parent, lines, ...JSON.parse(value) };
}

test('SIGKILL of the parent stops the child it tied to itself and removes the folder', async () => {
  const { parent, pid, folder } = await startParent('600');
  assert.equal(isRunning(pid), true);
  parent.kill('SIGKILL');
  await once(parent, 'exit');
  assert.equal(await holdsWithin5s(() => !isRunning(pid)), true);
  assert.equal(await holdsWithin5s(() => !existsSync(folder)), true);
});

test("SIGINT to the parent's process group stops the tied child and removes the folder", async () => {
  const { parent, pid, folder } = await startParent('600', { detached: true });
  process.kill(-parent.pid, 'SIGINT');
  await once(parent, 'exit');
  assert.equal(await holdsWithin5s(() => !isRunning(pid)), true);
  assert.equal(await holdsWithin5s(() => !existsSync(folder)), true);
});

test('SIGKILL of the parent after the tied child has exited still removes the folder', async () => {
  const { parent, lines, folder } = await startParent('0');
  assert.equal((await lines.next()).value, 'child exited');
  assert.equal(existsSync(folder), true);
  parent.kill('SIGKILL');
  await once(parent, 'exit');
  assert.equal(await holdsWithin5s(() => !existsSync(folder)), true);
});

test('stop() resolves once the child has exited, then removes the folder', async () => {
  const folder = await mkdtemp(resolve(tmpdir(), 'tied-process-'));
  const { child, stop } = spawnTied('sleep', ['600'], { removeAfter: folder });
  await stop();
  assert.equal(child.signalCode, 'SIGTERM');
  assert.equal(isRunning(child.pid), false);
  assert.equal(existsSync(folder), false);
});
