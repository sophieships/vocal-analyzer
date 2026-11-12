// A child process tied to the Node process that spawned it: it stops when that process exits,
// including by SIGKILL, when no exit handler runs. A watchdog `sh` reads a pipe whose only write end
// this process holds; the kernel closes it however this process dies, the watchdog reads EOF, sends
// the child SIGTERM, waits for it to exit and removes `removeAfter`. The watchdog runs in its own
// session, so a Ctrl-C or hangup from the terminal cannot stop it before it acts; the child stays
// in this process's group, so that Ctrl-C still reaches the child directly.
import { spawn } from 'node:child_process';
import { rm } from 'node:fs/promises';

const WATCHDOG = `read -r _
kill -TERM "$1" 2>/dev/null
while kill -0 "$1" 2>/dev/null; do sleep 0.2; done
if [ -n "$2" ]; then rm -rf "$2"; fi`;

// Spawns `command` with stdio ignored. `stop()` sends SIGTERM, resolves once the child has exited
// and then removes `removeAfter` when one is given.
export function spawnTied(command, args, { removeAfter, ...options } = {}) {
  const child = spawn(command, args, { ...options, stdio: 'ignore' });
  const exited = new Promise(done => child.once('exit', done));
  const watchdog = spawn('sh', ['-c', WATCHDOG, 'watchdog', String(child.pid), removeAfter ?? ''], {
    detached: true,
    stdio: ['pipe', 'ignore', 'ignore'],
  });
  watchdog.unref();
  watchdog.stdin.unref();
  // Once the child has exited its pid may be reused, so the watchdog must not outlive it.
  child.once('exit', () => watchdog.kill('SIGKILL'));
  return {
    child,
    async stop() {
      watchdog.kill('SIGKILL');
      if (child.exitCode === null) child.kill();
      await exited;
      if (removeAfter) await rm(removeAfter, { recursive: true, force: true });
    },
  };
}
