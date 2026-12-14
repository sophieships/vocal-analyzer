import { execFile } from 'node:child_process';

// One launcher per browser. Sum its descendant processes, excluding the sampler itself.
export function sampleRss() {
  return new Promise((resolve, reject) => {
    const ps = execFile(
      'ps',
      ['-axo', 'pid=,ppid=,rss='],
      { maxBuffer: 4194304 },
      (error, stdout) => {
        if (error) return reject(error);
        const children = new Map();
        for (const line of stdout.trim().split('\n')) {
          const [pid, parent, kib] = line.trim().split(/\s+/).map(Number);
          if (pid === ps.pid) continue;
          if (!children.has(parent)) children.set(parent, []);
          children.get(parent).push({ pid, kib });
        }
        function total(parent) {
          return (children.get(parent) ?? []).reduce(
            (sum, { pid, kib }) => sum + kib + total(pid),
            0
          );
        }
        resolve(total(process.pid));
      }
    );
  });
}
