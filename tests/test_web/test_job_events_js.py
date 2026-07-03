"""Node-driven unit tests for the shared per-job SSE watcher (vaJobEvents).

One implementation of the follow-a-job consumer that app.js/home.js/
practice.js used to hand-copy. Pins the behaviors the copies had drifted on:
keepalive (non-JSON) progress frames are ignored instead of throwing, native
reconnects are capped, and terminal errors carry the parsed payload. Skips
without node.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

JOB_EVENTS_JS = Path("src/vocal_analyzer/web/static/job-events.js")

HARNESS = r"""
const fs = require('fs');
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
global.window = undefined;
globalThis.apiClient = { getJobEvents: (id) => '/jobs/' + id + '/events' };

vm.runInThisContext(fs.readFileSync(p, 'utf8'), { filename: p });
const J = globalThis.vaJobEvents;

// Progress frames: JSON parses through; keepalive/non-JSON is IGNORED (the
// unguarded copy threw here and froze the Studio status line mid-analysis).
{
  const seen = [];
  J.watchJob('a', { onProgress: (d) => seen.push(d) });
  const src = sources.pop();
  src.emit('progress', JSON.stringify({ phase: 'pitch' }));
  src.emit('progress', ': keepalive');
  src.emit('snapshot', JSON.stringify({ message: 'hi' }));
  assert.deepStrictEqual(seen, [{ phase: 'pitch' }, { message: 'hi' }]);
  assert.strictEqual(src.closed, false);
}

// done: closes the source, then notifies.
{
  let done = 0;
  J.watchJob('b', { onDone: () => { done += 1; } });
  const src = sources.pop();
  src.emit('done', '');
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
  assert.deepStrictEqual(infos[0], { message: 'Analysis failed', payload: null });
}

// close() from the caller closes the source.
{
  const watcher = J.watchJob('f', {});
  const src = sources.pop();
  watcher.close();
  assert.strictEqual(src.closed, true);
}

// No apiClient -> null (callers guard).
{
  const saved = globalThis.apiClient;
  globalThis.apiClient = undefined;
  assert.strictEqual(J.watchJob('g', {}), null);
  globalThis.apiClient = saved;
}

console.log('OK');
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node is required for frontend JS tests")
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
