import assert from 'node:assert/strict';
import test from 'node:test';
import { presentReport } from '../../web/app/application/presentation';
import { profileCore, report } from './browser-application-fixture';
import { liveWorker } from './live-worker-fixture';

test('presentation recomputes band targets and keeps file metadata out of WASM', async (t) => {
  const core = await profileCore();
  const calls = t.mock.method(core, 'presentationJson');
  const saved = structuredClone(report);
  saved.timeline!.formant_tracks = [
    [0, 400, 1400, 2600],
    [0.25, 500, 1500, 2900],
  ];
  const first = presentReport(saved, { goal_profile: 'feminine_reference' }, {}, core);
  const next = presentReport(saved, { goal_profile: 'custom_tracking_only' }, {}, core);
  assert.equal(first.resonance_f1_f3!.summary.value_hz, 1150);
  assert.deepEqual(next.resonance_f1_f3, first.resonance_f1_f3);
  assert.equal(next.targets!.pitch, null);
  const [a] = calls.mock.calls.map(({ arguments: [payload] }) => JSON.parse(payload));
  assert.equal(a.analysis.audio_info.file_path, undefined);
});

test('a trapped presentation or profile call releases the core for the next reading', async (t) => {
  const { core } = await liveWorker();
  const instantiate = WebAssembly.instantiate;
  const trap = () => {
    throw new WebAssembly.RuntimeError('unreachable');
  };
  const fault = t.mock.method(
    WebAssembly,
    'instantiate',
    async (module: WebAssembly.Module, imports: WebAssembly.Imports) => {
      const { exports } = await instantiate(module, imports);
      return { exports: { ...exports, presentation_run: trap, goal_profile_run: trap } };
    }
  );
  for (const method of ['presentationJson', 'goalProfileJson'] as const) {
    const failed = await core();
    assert.throws(() => failed[method]('{}'), WebAssembly.RuntimeError);
  }
  assert.equal(fault.mock.callCount(), 2);
  fault.mock.restore();
  const reading = presentReport(report, { goal_profile: 'feminine_reference' }, {}, await core());
  assert.deepEqual(reading.targets!.pitch, { low: 165, high: 255 });
});

test('a malformed profile or presentation from the core is a contract error', async (t) => {
  const core = await profileCore();
  for (const [method, answers] of [
    ['goalProfileJson', ['null', '{"key":"feminine_reference"}']],
    ['presentationJson', ['null', '[]', '{"metrics":[null]}']],
  ] as const) {
    for (const answer of answers) {
      const broken = t.mock.method(core, method, () => answer);
      assert.throws(
        () => presentReport(report, { goal_profile: 'feminine_reference' }, {}, core),
        { code: 'CONTRACT_INVALID' },
        `${method} ${answer}`
      );
      broken.mock.restore();
    }
  }
});
