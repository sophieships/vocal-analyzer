"""Node-driven unit tests for the shared per-job SSE watcher (job-events.ts).

One implementation of the follow-a-job consumer that studio/app.ts, home.ts and
practice.ts used to hand-copy. Pins the behaviors the copies had drifted on:
keepalive (non-JSON) progress frames are ignored instead of throwing, native
reconnects are capped, and terminal errors carry the parsed payload. Skips
without node.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

JOB_EVENTS_JS = Path("web/app/job-events.ts")

HARNESS = r"""
const vm = require('vm');
const assert = require('assert');
const [p] = process.argv.slice(2);

// EventSource stub: capture listeners so the test can push frames.
const sources = [];
class FakeEventSource {
  constructor(url) {
    this.url = url;
    this.closed = false;
    this.listeners = {};
    sources.push(this);
  }
  addEventListener(name, fn) { this.listeners[name] = fn; }
  emit(name, data) { this.listeners[name]({ data }); }
  close() { this.closed = true; }
}
globalThis.EventSource = FakeEventSource;
global.window = globalThis;
globalThis.location = { origin: 'http://localhost' };
(async () => {
const {bundleModule} = await import(process.cwd() + '/tests/web_golden/module-entry.mjs');
vm.runInThisContext((await bundleModule(p, 'JobModule')).toString(), {filename: p});
const J = JobModule.jobEvents;

// Progress frames: JSON parses through; keepalive/non-JSON is IGNORED (the
// unguarded copy threw here and froze the Studio status line mid-analysis).
{
  const seen = [];
  J.watchJob('a', { onProgress: (d) => seen.push(d) });
  const src = sources.pop();
  const first = { phase: 'pitch', fraction: .7, message: 'pitch', filename: null };
  src.emit('progress', JSON.stringify(first));
  src.emit('progress', ': keepalive');
  const second = { phase: 'analyzing', fraction: .7, message: 'hi', filename: null };
  src.emit('snapshot', JSON.stringify(second));
  assert.deepStrictEqual(seen, [first, second]);
  assert.strictEqual(src.closed, false);
}

// done: closes the source, then notifies.
{
  let done = 0;
  J.watchJob('b', { onDone: () => { done += 1; } });
  const src = sources.pop();
  src.emit('done', JSON.stringify({ job_id: 'b' }));
  assert.strictEqual(done, 1);
  assert.strictEqual(src.closed, true);
}

// Native reconnects (no payload): transient until the cap, then exhausted +
// closed — a dead server can't leave a zombie connection.
{
  const infos = [];
  J.watchJob('c', { maxReconnects: 2, onError: (i) => infos.push(i) });
  const src = sources.pop();
  src.emit('error', undefined);
  src.emit('error', undefined);
  assert.deepStrictEqual(infos, [{ transient: true }, { transient: true }]);
  assert.strictEqual(src.closed, false);
  src.emit('error', undefined);
  assert.deepStrictEqual(infos[2], { exhausted: true });
  assert.strictEqual(src.closed, true);
}

// Terminal server error: closed, message extracted, parsed payload attached.
{
  const infos = [];
  J.watchJob('d', { onError: (i) => infos.push(i) });
  const src = sources.pop();
  src.emit('error', JSON.stringify({ code: 'boom', message: 'Transcription failed' }));
  assert.strictEqual(src.closed, true);
  assert.strictEqual(infos[0].message, 'Transcription failed');
  assert.deepStrictEqual(infos[0].payload, { code: 'boom', message: 'Transcription failed' });
}

// Terminal error with an unparsable payload: generic message, null payload.
{
  const infos = [];
  J.watchJob('e', { onError: (i) => infos.push(i) });
  const src = sources.pop();
  src.emit('error', 'not json');
  assert.strictEqual(infos[0].payload.code, 'CONTRACT_INVALID');
  assert.strictEqual(src.closed, true);
}

// close() from the caller closes the source.
{
  const watcher = J.watchJob('f', {});
  const src = sources.pop();
  watcher.close();
  assert.strictEqual(src.closed, true);
}

// No EventSource -> null (callers guard).
{
  const saved = globalThis.EventSource;
  globalThis.EventSource = undefined;
  assert.strictEqual(J.watchJob('g', {}), null);
  globalThis.EventSource = saved;
}

console.log('OK');
})().catch(error => {console.error(error); process.exitCode = 1;});
"""


@pytest.mark.requires_node
def test_job_events_watcher(tmp_path: Path) -> None:
    harness = tmp_path / "harness.cjs"
    harness.write_text(HARNESS, encoding="utf-8")
    result = subprocess.run(
        ["node", str(harness), str(JOB_EVENTS_JS)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, f"node harness failed:\n{result.stdout}\n{result.stderr}"
    assert "OK" in result.stdout
