// ADR 0007's two application-boundary parity cases in the browser build: the browser application on
// its real store, with the inputs and the expected values of tests/fixtures/web/runtime-parity-cases.json,
// which test_runtime_parity_cases.py holds the installed server to. The current-band case runs from
// that pytest file, which hands it the installed server's stored and presented report and a Python
// that runs the worker's present_json.
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import cases from '../fixtures/web/runtime-parity-cases.json';
import { createBrowserApplication } from '../../web/app/application/browser';
import { validate, type AnalysisReport } from '../../web/app/application/contracts';
import { recomputeFailedSpeakerVectors } from '../../web/app/inference/speaker-analysis';
import { setup, terminal } from './browser-application-fixture';
import { withSpeaker, withWorkerGlobal } from './speaker-fixture';

/** What the acoustic worker does for a `present` request: browser_entry.present_json on the same input. */
function presentJson(python: string) {
  const script =
    'import sys; sys.path.insert(0, "web/browser-runtime")\n' +
    'from browser_entry import present_json\nsys.stdout.write(present_json(sys.stdin.read()))';
  return async (report: AnalysisReport, context: { config: unknown; preferences: unknown }) => {
    const encoded = execFileSync(python, ['-c', script], {
      input: JSON.stringify({ report, ...context }),
      encoding: 'utf8',
    });
    return validate('AnalysisReport', JSON.parse(encoded).report);
  };
}

const fixture = process.env.VA_PARITY_FIXTURE;
test(
  'browser: a saved report re-presents under the current band',
  { skip: !fixture && 'run by test_runtime_parity_cases.py' },
  async () => {
    const { report, installed } = JSON.parse(readFileSync(fixture!, 'utf8'));
    const { goal_profile, target_overrides, expected } = cases.current_band_represent;
    const { context } = await setup();
    context.runtime.analyze = async () => validate('AnalysisReport', report);
    context.runtime.presentReport = presentJson(process.env.VA_PYTHON!);
    const app = createBrowserApplication(context);
    try {
      await app.updateConfig({ goal_profile: goal_profile as 'feminine_reference' });
      const { job_id: id } = await app.startAnalysis(
        new File(['source'], 'take.wav', { type: 'audio/wav' }),
        {}
      );
      assert.equal(await terminal(app, id), 'done');
      const analyzed = structuredClone((await context.store.getSession(id)).result);
      await app.patchPreferences({ target_overrides });

      const presented = (await app.getSession(id)).result!;

      assert.deepEqual(presented.targets?.pitch, expected.presented_pitch_band);
      assert.deepEqual(presented.presented_profile, expected.presented_profile);
      const stored = (await context.store.getSession(id)).result!;
      assert.deepEqual(stored, analyzed);
      assert.equal(stored.provenance?.profile.key, expected.stored_profile.key);
      assert.deepEqual(
        stored.provenance?.profile.target_bands.pitch,
        expected.stored_profile.pitch_band
      );
      assert.deepEqual(stored.provenance?.profile.overrides, expected.stored_profile.overrides);
      // The installed server presents the same stored report to the same bands.
      for (const key of ['targets', 'target_directions', 'presented_profile', 'metrics'] as const)
        assert.deepEqual(presented[key], installed[key], key);
    } finally {
      app.dispose();
      context.store.close();
    }
  }
);

test('browser: a failed speaker vector save completes the job and is recomputed', (t) =>
  withWorkerGlobal(async () => {
    t.mock.method(console, 'error', () => {});
    const { faults, expected } = cases.speaker_vector_save_failure;
    const { context } = await setup();
    const saveFails = {
      error: new DOMException('The quota has been exceeded.', faults.browser) as Error | null,
    };
    const speaker = withSpeaker(context, false, saveFails);
    const app = createBrowserApplication(context);
    try {
      const { job_id: id } = await app.startAnalysis(
        new File(['source'], 'voice.wav', { type: 'audio/wav' }),
        {}
      );
      assert.equal(await terminal(app, id), 'done');

      const job = await app.getJob(id);
      assert.equal(job.status, expected.status);
      assert.equal(job.error, expected.error);
      assert.deepEqual(job.speaker_vector_error, {
        code: expected.speaker_vector_error.code,
        message: expected.speaker_vector_error.message.replace('{fault}', faults.browser),
      });
      assert.deepEqual(
        (await app.listSessions()).items.map((item) => item.id),
        [id]
      );
      assert.equal(await (await context.store.sessionAudio(id)).text(), 'source');

      saveFails.error = null;
      await recomputeFailedSpeakerVectors(context.store, speaker.speaker, speaker.history);
      assert.equal((await app.getJob(id)).speaker_vector_error, expected.after_recompute);
    } finally {
      app.dispose();
      speaker.dispose();
      context.store.close();
    }
  }));
