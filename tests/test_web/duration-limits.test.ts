// The analysis and live limits each adapter reports, and the upload path that follows the limit
// a refusal reports rather than a constant of its own.
import assert from 'node:assert/strict';
import test from 'node:test';
import defaults from '../../web/app/application/catalog.json';
import { ApplicationError } from '../../web/app/application/contracts';
import { createBrowserApplication } from '../../web/app/application/browser';
import { createHttpApplication } from '../../web/app/application/http';
import {
  audioDurationSeconds,
  startAnalysisWithinCap,
} from '../../web/app/application/audio-length';
import { recordingFile } from '../../web/app/application/wav';
import { setup } from './browser-application-fixture';

test('the installed app reports no analysis limit and a 10-minute live limit', async () => {
  const app = createHttpApplication({
    fetch: async () => new Response(JSON.stringify(defaults.config)),
    eventSource: () => new EventTarget() as EventSource,
    webSocket: () => {
      throw new Error('Unexpected socket');
    },
    origin: 'http://localhost:8642',
    authKey: () => null,
    authError: () => null,
  });
  const { analysisMaxSeconds, liveMaxSeconds } = await app.getCapabilities();
  assert.deepEqual(
    { analysisMaxSeconds, liveMaxSeconds },
    { analysisMaxSeconds: null, liveMaxSeconds: 600 }
  );
});

test('the browser reports 30 minutes for imports and 5 for live takes', async () => {
  const { context } = await setup();
  const { analysisMaxSeconds, liveMaxSeconds } =
    await createBrowserApplication(context).getCapabilities();
  assert.deepEqual(
    { analysisMaxSeconds, liveMaxSeconds },
    { analysisMaxSeconds: 1800, liveMaxSeconds: 300 }
  );
});

test('an upload over the reported limit is cut to that limit when the person agrees, keeping the original as input', async () => {
  const rate = 8000;
  const long = recordingFile([new Int16Array(5 * rate).buffer], 5 * rate, rate, 'long.wav');
  const calls: { seconds: number | null; original?: File }[] = [];
  const app = {
    async startAnalysis(file: File, _settings: object, original?: File) {
      calls.push({ seconds: await audioDurationSeconds(file), original });
      if (calls.length === 1)
        throw new ApplicationError('AUDIO_TOO_LONG', 'This recording is 5 s long.', undefined, {
          max_seconds: 3,
        });
      return { job_id: 'cut' };
    },
  };
  const questions: [string, number][] = [];
  const accepted = await startAnalysisWithinCap(app, long, {}, async (message, maxSeconds) => {
    questions.push([message, maxSeconds]);
    return true;
  });
  assert.deepEqual(accepted, { job_id: 'cut' });
  assert.deepEqual(questions, [
    [
      'This recording is 5 s long. Analyze the first 3 s? Only that part of the recording is kept.',
      3,
    ],
  ]);
  assert.equal(calls[1].seconds, 3);
  assert.equal(calls[1].original, long);
});
