// One scenario through both ApplicationOperations adapters: save the person's words, reopen the
// recording, re-analyze with them, and open the new recording, whose edit names the job that used
// it. The HTTP adapter talks to a stub of the installed routes as test_transcript_api.py and the
// rerun tests pin them; the browser adapter runs on the in-memory browser store, with a runtime
// standing in for the worker's Python (test_browser_entry_provenance.py has the real rule).
import assert from 'node:assert/strict';
import test from 'node:test';
import { createBrowserApplication } from '../../web/app/application/browser';
import type { Contracts } from '../../web/app/application/contracts';
import { createHttpApplication } from '../../web/app/application/http';
import type { ApplicationOperations } from '../../web/app/application/operations';
import { report, setup, terminal } from './browser-application-fixture';

type EditedTranscript = Contracts['EditedTranscript'];

/** What the rule makes of "hello world" (0-0.5 s, 0.6-1 s) typed as "hello there". */
const edit: EditedTranscript = {
  schema: 1, edited_at: '2026-11-01T10:00:00+00:00', consumed_by: null,
  whisper_words: [{ text: 'hello', start: 0, end: 0.5 }, { text: 'world', start: 0.6, end: 1 }],
  words: [{ text: 'hello', start: 0, end: 0.5, changed: false }, { text: 'there', start: 0.6, end: 1, changed: true }],
};
const typed = [{ text: 'hello' }, { text: 'there' }];
const provenance = (edited: boolean) => ({ method_versions: edited ? { transcript_edit: '1' } : {}, analysis_settings: {},
  input_sha256: null, stored_sha256: null,
  runtime: { kind: 'browser', runtime_id: 'test-runtime', runtime_manifest_sha256: 'b'.repeat(64), application_sha256: 'c'.repeat(64) },
  profile: { key: 'feminine_reference', target_bands: {}, target_directions: {}, overrides: {} } });

interface Adapter { app: ApplicationOperations; id: string; finish(jobId: string): Promise<void>; seen: string[]; close(): void }

/** The installed routes: PUT stores the edit, a rerun with edited words completes as job j2 carrying it consumed. */
function http(): Adapter {
  const seen: string[] = [];
  let stored: EditedTranscript | null = null;
  const session = (id: string, edited: EditedTranscript | null) => ({ id, filename: 'take.wav', label: null,
    timestamp: '2026-11-01T09:00:00Z', has_audio: true, result: report, edited_transcript: edited });
  const app = createHttpApplication({
    fetch: async (input: RequestInfo | URL, init?: RequestInit) => {
      const path = String(input);
      const method = init?.method ?? 'GET';
      if (method === 'PUT' && path === '/api/v1/sessions/s1/transcript') {
        seen.push('PUT ' + JSON.stringify(JSON.parse(String(init?.body)).words.map((word: { text: string }) => word.text)));
        stored = edit;
        return Response.json(stored);
      }
      if (method === 'POST' && path === '/api/v1/sessions/s1/jobs') {
        seen.push('POST transcript_source=' + (init?.body as FormData).get('transcript_source'));
        return Response.json({ job_id: 'j2', status: 'queued' });
      }
      if (path === '/api/v1/sessions/s1') return Response.json(session('s1', stored));
      if (path === '/api/v1/sessions/j2') return Response.json(session('j2', stored && { ...stored, consumed_by: { method_version: '1', job_id: 'j2', at: '2026-11-01T10:01:00+00:00' } }));
      return Response.json({ error: { code: 'not_found', message: path, status: 404 } }, { status: 404 });
    },
    eventSource: () => new EventTarget() as EventSource,
    webSocket: () => { throw new Error('Unexpected socket'); },
    origin: 'http://localhost:8642', authKey: () => null, authError: () => null,
  });
  return { app, id: 's1', seen, finish: async () => {}, close() {} };
}

/** The browser build with one analysed recording; its runtime answers the edit and stamps the analysis. */
async function browser(): Promise<Adapter> {
  const { context } = await setup();
  const seen: string[] = [];
  context.editTranscript = async input => { seen.push('edit ' + JSON.stringify(input.words.map(word => word.text))); return edit; };
  const app = createBrowserApplication(context);
  const { job_id: id } = await app.startAnalysis(new File(['source'], 'take.wav', { type: 'audio/wav' }), {});
  assert.equal(await terminal(app, id), 'done');
  context.runtime.analyze = async task => {
    seen.push('analyze ' + JSON.stringify(task.editedTranscript?.words.map(word => word.text) ?? null));
    return { ...report, provenance: { ...provenance(!!task.editedTranscript), rerun_of: task.provenance.rerun_of ?? undefined } };
  };
  return { app, id, seen, finish: async jobId => { assert.equal(await terminal(app, jobId), 'done'); },
    close() { app.dispose(); context.store.close(); } };
}

/** The scenario: what each step answered, with the runtime questions the adapter asked. */
async function edited(adapter: Adapter) {
  const { app, id } = adapter;
  const saved = await app.putSessionTranscript(id, typed, async () => { adapter.seen.push('runtime asked'); return true; });
  const reopened = (await app.getSession(id)).edited_transcript;
  const { job_id: rerun } = await app.rerunSession(id, {}, 'edited');
  await adapter.finish(rerun);
  const carried = (await app.getSession(rerun)).edited_transcript;
  return { rerun, saved, reopened, carried };
}

for (const [name, open] of [['installed', async () => http()], ['browser', browser]] as const) {
  test(`${name}: saved words reopen with the recording and the re-analysis with them carries them consumed`, async () => {
    const adapter = await open();
    const { rerun, saved, reopened, carried } = await edited(adapter);

    assert.deepEqual(reopened, saved);
    assert.deepEqual(carried?.words, saved.words);
    assert.deepEqual(carried?.whisper_words, saved.whisper_words);
    assert.equal(carried?.consumed_by?.method_version, '1');
    assert.equal(carried?.consumed_by?.job_id, rerun);
    adapter.close();
  });
}

test('the installed adapter sends the words and the source and never asks about the runtime', async () => {
  const adapter = http();
  await edited(adapter);
  assert.deepEqual(adapter.seen, ['PUT ["hello","there"]', 'POST transcript_source=edited']);
});

test('the browser adapter asks about the runtime before it times the words, and analyses the saved ones', async () => {
  const adapter = await browser();
  const { carried } = await edited(adapter);
  assert.deepEqual(adapter.seen, ['runtime asked', 'edit ["hello","there"]', 'analyze ["hello","there"]']);
  // The fixture clock reads 1000 ms when the job takes the words.
  assert.equal(carried?.consumed_by?.at, '1970-01-01T00:00:01.000Z');
  adapter.close();
});
