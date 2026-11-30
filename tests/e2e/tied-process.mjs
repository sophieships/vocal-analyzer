// A child process tied to the Node process that spawned it: it stops when that process exits,
// including by SIGKILL, when no exit handler runs. A watchdog `sh` reads a pipe whose only write end
// this process holds; the kernel closes it however this process dies. At EOF the watchdog sends the
// child SIGTERM and waits for it to exit, unless this process has already told it that the child
// exited, and then removes `removeAfter`. The watchdog runs in its own session, so a Ctrl-C or
// hangup from the terminal cannot stop it before it acts; the child stays in this process's group,
// so that Ctrl-C still reaches the child directly.
import { spawn } from 'node:child_process';
import { rm } from 'node:fs/promises';

// Once the child has exited its pid may be reused, so after `exited` the watchdog never signals it.
const WATCHDOG = `gone=
while read -r line; do [ "$line" = exited ] && gone=1; done
if [ -z "$gone" ]; then
  kill -TERM "$1" 2>/dev/null
  while kill -0 "$1" 2>/dev/null; do sleep 0.2; done
fi
if [ -n "$2" ]; then rm -rf "$2"; fi`;

// Spawns `command` with stdio ignored. `stop()` sends SIGTERM, resolves once the child has exited
// and then removes `removeAfter` when one is given.
export function spawnTied(command, args, { removeAfter, ...options } = {}) {
  const child = spawn(command, args, { ...options, stdio: 'ignore' });
  const exited = new Promise((done) => child.once('exit', done));
  const watchdog = spawn('sh', ['-c', WATCHDOG, 'watchdog', String(child.pid), removeAfter ?? ''], {
    detached: true,
    stdio: ['pipe', 'ignore', 'ignore'],
  });
  watchdog.unref();
  watchdog.stdin.unref();
  // A watchdog that has been killed has nothing left to be told.
  watchdog.stdin.on('error', (error) => {
    if (error.code !== 'EPIPE') throw error;
  });
  child.once('exit', () => watchdog.stdin.write('exited\n'));
  return {
    child,
    async stop() {
      if (child.exitCode === null) child.kill();
      await exited;
      if (removeAfter) await rm(removeAfter, { recursive: true, force: true });
      watchdog.stdin.end();
    },
  };
}
