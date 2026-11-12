// A parent for tied-process.test.mjs: ties `sleep <seconds>` (the first argument), a stand-in for a
// long-running server, to this process with a temporary folder to remove, prints the child's pid
// and the folder as one JSON line, prints `child exited` when the child exits, and stays alive
// until it is signalled.
import { mkdtemp } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { resolve } from 'node:path';

import { spawnTied } from '../e2e/tied-process.mjs';

const folder = await mkdtemp(resolve(tmpdir(), 'tied-process-'));
const { child } = spawnTied('sleep', [process.argv[2]], { removeAfter: folder });
process.stdout.write(`${JSON.stringify({ pid: child.pid, folder })}\n`);
child.once('exit', () => process.stdout.write('child exited\n'));
setInterval(() => {}, 60_000);
