import assert from 'node:assert/strict';
import test from 'node:test';
import {
  audioDurationSeconds,
  startAnalysisWithinCap,
} from '../../web/app/application/audio-length';
import { ApplicationError } from '../../web/app/application/contracts';
import type { Contracts } from '../../web/app/application/contracts';
import { recordingFile } from '../../web/app/application/wav';

const RATE = 8000;
const long = recordingFile([new Int16Array(5 * RATE).buffer], 5 * RATE, RATE, 'long.wav');
type Settings = Contracts['AnalysisSettings'];

/** An application that refuses anything longer than two seconds, reporting `details`. */
function capped(details?: Record<string, unknown>) {
  const calls: { seconds: number | null; settings: Settings; original?: File }[] = [];
  return {
    calls,
    async startAnalysis(file: File, settings: Settings, original?: File) {
      const seconds = await audioDurationSeconds(file);
      calls.push({ seconds, settings, original });
      if (seconds !== 2)
        throw new ApplicationError('AUDIO_TOO_LONG', 'Too long.', undefined, details);
      return { job_id: 'cut' };
    },
  };
}

test('analyzing the beginning keeps the settings chosen for the whole recording', async () => {
  const app = capped({ max_seconds: 2 });
  const settings = { pitch_floor: 90, pitch_ceiling: 450 };
  const accepted = await startAnalysisWithinCap(app, long, settings, async () => true);
  assert.equal(accepted?.job_id, 'cut');
  assert.deepEqual(app.calls, [
    { seconds: 5, settings, original: undefined },
    { seconds: 2, settings, original: long },
  ]);
});

test('a refusal that names no limit is reported without asking to cut', async () => {
  const app = capped();
  await assert.rejects(
    startAnalysisWithinCap(app, long, {}, async (message) => assert.fail(message)),
    { code: 'AUDIO_TOO_LONG', message: 'Too long.' }
  );
  assert.equal(app.calls.length, 1);
});
