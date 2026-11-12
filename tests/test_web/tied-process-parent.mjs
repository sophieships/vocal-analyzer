// A parent for tied-process.test.mjs: ties `sleep 600`, a stand-in for a long-running server, to
// this process with a temporary folder to remove, prints the child's pid and the folder as one JSON
// line, and stays alive until it is signalled.
import { mkdtemp } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { resolve } from 'node:path';

import { spawnTied } from '../e2e/tied-process.mjs';

const folder = await mkdtemp(resolve(tmpdir(), 'tied-process-'));
const { child } = spawnTied('sleep', ['600'], { removeAfter: folder });
process.stdout.write(`${JSON.stringify({ pid: child.pid, folder })}\n`);
setInterval(() => {}, 60_000);
