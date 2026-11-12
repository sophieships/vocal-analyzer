import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { existsSync } from 'node:fs';
import { mkdtemp } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { resolve } from 'node:path';
import { once } from 'node:events';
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
  while (!holds() && Date.now() < deadline) await new Promise(next => setTimeout(next, 100));
  return holds();
}

// Starts tied-process-parent.mjs and returns it with the pid and folder it printed.
async function startParent(options) {
  const parent = spawn(process.execPath, [PARENT], { stdio: ['ignore', 'pipe', 'inherit'], ...options });
  let output = '';
  for await (const chunk of parent.stdout) {
    output += chunk;
    if (output.includes('\n')) break;
  }
  return { parent, ...JSON.parse(output) };
}

test('SIGKILL of the parent stops the child it tied to itself and removes the folder', async () => {
  const { parent, pid, folder } = await startParent();
  assert.equal(isRunning(pid), true);
  parent.kill('SIGKILL');
  await once(parent, 'exit');
  assert.equal(await holdsWithin5s(() => !isRunning(pid)), true);
  assert.equal(await holdsWithin5s(() => !existsSync(folder)), true);
});

test('SIGINT to the parent\'s process group stops the tied child', async () => {
  const { parent, pid } = await startParent({ detached: true });
  process.kill(-parent.pid, 'SIGINT');
  await once(parent, 'exit');
  assert.equal(await holdsWithin5s(() => !isRunning(pid)), true);
});

test('stop() resolves once the child has exited, then removes the folder', async () => {
  const folder = await mkdtemp(resolve(tmpdir(), 'tied-process-'));
  const { child, stop } = spawnTied('sleep', ['600'], { removeAfter: folder });
  await stop();
  assert.equal(child.signalCode, 'SIGTERM');
  assert.equal(isRunning(child.pid), false);
  assert.equal(existsSync(folder), false);
});
