import assert from 'node:assert/strict';
import test from 'node:test';
import { createHttpApplication } from '../../web/app/application/http';
import { makeEditedTranscript } from './transcript-fixture';

function recordingApp(answer: unknown) {
  const calls: Array<{ url: string; method: string; body: unknown }> = [];
  const app = createHttpApplication({
    fetch: async (input: RequestInfo | URL, init?: RequestInit) => {
      calls.push({ url: String(input), method: init?.method ?? 'GET', body: init?.body });
      return Response.json(answer);
    },
    eventSource: () => new EventTarget() as EventSource,
    webSocket: () => {
      throw new Error('Unexpected socket');
    },
    origin: 'http://localhost:8642',
    authKey: () => null,
    authError: () => null,
  });
  return { app, calls };
}

const stored = makeEditedTranscript({
  edited_at: '2026-10-31T09:00:00+00:00',
  whisper_words: [{ text: 'Hi', start: 0.5, end: 0.9 }],
  words: [{ text: 'Hello', start: 0.5, end: 0.9, changed: true }],
});

test('an edited transcript is PUT to the session as JSON words', async () => {
  const { app, calls } = recordingApp(stored);
  await app.putSessionTranscript('s1', [{ text: 'Hello', start: 0.5, end: 0.9 }], async () =>
    assert.fail('Unexpected browser runtime check in the installed adapter.')
  );
  assert.equal(calls[0].method, 'PUT');
  assert.equal(calls[0].url, '/api/v1/sessions/s1/transcript');
  assert.deepEqual(JSON.parse(String(calls[0].body)), {
    words: [{ text: 'Hello', start: 0.5, end: 0.9 }],
  });
});

test('a re-analysis with the edited words sends transcript_source=edited; without one it sends none', async () => {
  const { app, calls } = recordingApp({ job_id: 'j2', status: 'queued' });
  await app.rerunSession('s1', {}, 'edited');
  await app.rerunSession('s1', {});
  assert.equal((calls[0].body as FormData).get('transcript_source'), 'edited');
  assert.equal((calls[1].body as FormData).get('transcript_source'), null);
});
