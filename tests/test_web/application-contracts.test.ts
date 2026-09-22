import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import defaults from '../../web/app/application/catalog.json';
import { ApplicationError, validate, validateSettings } from '../../web/app/application/contracts';
import { createHttpApplication } from '../../web/app/application/http';
import {
  isCurrentEvent,
  parseWorkerEvent,
  parseWorkerRequest,
} from '../../web/app/application/worker-protocol';

function environment(fetcher: typeof fetch = async () => new Response('{}')) {
  return {
    fetch: fetcher,
    eventSource: () => new EventTarget() as EventSource,
    webSocket: () => {
      throw new Error('Unexpected socket');
    },
    origin: 'http://localhost:8642',
    authKey: () => null,
    authError: (status: number) => (status === 403 ? 'Update your access key in Settings.' : null),
  };
}
test('invalid settings and versions fail while nullable scientific values survive', () => {
  const report = {
    analysis: {
      audio_info: {
        duration_seconds: 1,
        sample_rate: 16000,
        num_channels: 1,
        file_path: 'voice.wav',
      },
      pitch: {
        mean: 200,
        median: 200,
        min: 180,
        max: 220,
        std_dev: 10,
        range: 40,
        percentage_voiced: 1,
      },
      formants: {},
      harmonicity: { mean_hnr_db: null },
      spectral_tilt: null,
    },
    timeline: {
      duration: 1,
      pitch_contour: [[0, null]],
      formant_tracks: [[0, null, null, null]],
      intensity_contour: [],
      waveform_samples: [],
      waveform_sample_rate: 4000,
    },
    metrics: [{ key: 'f0', label: 'Pitch', category: 'primary', value: null }],
  };
  assert.equal(validate('AnalysisReport', report).analysis.harmonicity.mean_hnr_db, null);
  assert.throws(
    () =>
      validate('AnalysisReport', {
        analysis: { ...report.analysis, harmonicity: { mean_hnr_db: 'missing' } },
      }),
    ApplicationError,
  );
  assert.throws(() => validateSettings({ pitch_floor: 500, pitch_ceiling: 100 }), ApplicationError);
  assert.throws(() => validateSettings({ model: 'unsupported-model' }), ApplicationError);
  assert.throws(() => validateSettings({ typo: true }), ApplicationError);
  assert.throws(() => validateSettings({ pitch_floor: Number.NaN }), ApplicationError);
  assert.throws(
    () => validateSettings({ pitch_ceiling: Number.POSITIVE_INFINITY }),
    ApplicationError,
  );
  assert.deepEqual(
    validate('PreferencesPatch', {
      surface_display: { analyze: null },
      target_overrides: { f0: null },
    }),
    { surface_display: { analyze: null }, target_overrides: { f0: null } },
  );
  assert.throws(() => validate('Preferences', { schema_version: 900 }), ApplicationError);
  assert.throws(
    () => validate('RealtimePacket', { schema_version: 'realtime-packet-v99' }),
    ApplicationError,
  );
});
test('worker variants fence stale generations and reject malformed input', () => {
  const active = { requestId: 'req', jobId: 'job', generation: 2 };
  const request = {
    ...active,
    version: 1,
    type: 'analyze',
    audio: { id: 'audio', kind: 'audio' },
    filename: 'voice.wav',
    config: defaults.config,
    preferences: defaults.preferences,
    settings: {},
  };
  assert.equal(parseWorkerRequest(request).type, 'analyze');
  const event = parseWorkerEvent({ ...active, version: 1, type: 'cancelled' });
  assert.equal(isCurrentEvent(event, active), true);
  assert.equal(isCurrentEvent(event, { ...active, generation: 3 }), false);
  assert.throws(() => parseWorkerRequest({ ...request, version: 2 }), ApplicationError);
  assert.throws(() => parseWorkerRequest({ ...request, generation: -1 }), ApplicationError);
  assert.throws(() => parseWorkerEvent({ ...event, type: 'unknown' }), ApplicationError);
});
test('HTTP errors preserve auth and unsupported capability semantics', async () => {
  const app = createHttpApplication(
    environment(
      async () =>
        new Response(
          JSON.stringify({ code: 'forbidden', message: 'Forbidden', details: { scope: 'write' } }),
          { status: 403 },
        ),
    ),
  );
  await assert.rejects(
    app.deleteSession('job'),
    (error) =>
      error instanceof ApplicationError &&
      error.status === 403 &&
      error.message.includes('Settings') &&
      error.details?.scope === 'write',
  );
  await assert.rejects(
    app.cancelJob('job'),
    (error) => error instanceof ApplicationError && error.code === 'CAPABILITY_UNSUPPORTED',
  );
});
test('SSE tolerates keepalives, bounds reconnects and validates terminal identities', () => {
  class Source extends EventTarget {
    closed = false;
    close() {
      this.closed = true;
    }
  }
  const source = new Source();
  const events: string[] = [];
  const app = createHttpApplication({
    ...environment(),
    eventSource: () => source as unknown as EventSource,
  });
  app.watchJob('job', (event) => events.push(event.type));
  source.dispatchEvent(new MessageEvent('progress', { data: ': keepalive' }));
  source.dispatchEvent(
    new MessageEvent('progress', {
      data: JSON.stringify({
        phase: 'analyzing',
        fraction: 0.7,
        message: 'Analyzing',
        filename: 'take.wav',
      }),
    }),
  );
  source.dispatchEvent(new Event('error'));
  source.dispatchEvent(new MessageEvent('done', { data: JSON.stringify({ job_id: 'wrong' }) }));
  assert.deepEqual(events, ['progress', 'reconnecting', 'error']);
  assert.equal(source.closed, true);
});
test(
  'HTTP adapter consumes actual FastAPI Studio payloads',
  { skip: !process.env.VA_HTTP_FIXTURE },
  async () => {
    const fixture = JSON.parse(readFileSync(process.env.VA_HTTP_FIXTURE!, 'utf8')) as {
      jobId: string;
      responses: Record<string, string>;
      liveMessages: unknown[];
    };
    const calls: string[] = [];
    const app = createHttpApplication(
      environment(async (input, init) => {
        const path = String(input);
        calls.push(path);
        if (init?.method === 'HEAD') return new Response(null);
        if (path === '/api/v1/jobs' && init?.method === 'POST') {
          const form = init.body as FormData;
          assert.equal(form.get('model'), 'small');
          assert.ok(form.get('file') instanceof File);
          return Response.json({ job_id: fixture.jobId });
        }
        assert.ok(path in fixture.responses, path);
        return new Response(fixture.responses[path]);
      }),
    );
    const config = await app.getConfig();
    assert.ok(config.analysis_settings);
    await app.getCatalog();
    await app.getProfiles();
    await app.getPreferences();
    const accepted = await app.startAnalysis(new File(['RIFF'], 'voice.wav'), { model: 'small' });
    assert.equal(accepted.job_id, fixture.jobId);
    const job = await app.getJob(accepted.job_id);
    assert.equal(job.status, 'done');
    const session = await app.getSession(fixture.jobId);
    assert.ok(session.result.analysis.pitch.mean > 0);
    assert.ok((await app.listSessions()).items.some((item) => item.id === fixture.jobId));
    assert.equal(
      (await app.sessionAudio(fixture.jobId)).url,
      `/api/v1/sessions/${fixture.jobId}/audio`,
    );
    assert.equal(
      JSON.parse(await (await app.exportSession(fixture.jobId)).text()).id,
      fixture.jobId,
    );
    const frames = fixture.responses[`/api/v1/jobs/${fixture.jobId}/events`]
      .split('\n\n')
      .filter(Boolean);
    const progress = frames.find((frame) => frame.startsWith('event: snapshot'))!;
    validate('JobProgress', JSON.parse(progress.split('data: ')[1]));
    assert.ok(calls.length >= 10);
    const socket = {
      readyState: 1,
      onopen: null,
      onmessage: null,
      onclose: null,
      onerror: null,
      send() {},
      close() {
        this.readyState = 3;
      },
    } as unknown as WebSocket;
    const live = createHttpApplication({ ...environment(), webSocket: () => socket });
    const events: string[] = [];
    live.startLive({}, (event) => events.push(event.type));
    for (const frame of fixture.liveMessages)
      socket.onmessage!(new MessageEvent('message', { data: JSON.stringify(frame) }));
    assert.deepEqual(events, ['started', 'discarded']);
  },
);

test('live operations preserve authenticated handshake, controls and invalid-message errors', () => {
  const sent: (string | ArrayBuffer)[] = [];
  const events: string[] = [];
  const socket = {
    readyState: 1,
    onopen: null,
    onmessage: null,
    onclose: null,
    onerror: null,
    send(data: string | ArrayBuffer) {
      sent.push(data);
    },
    close() {
      this.readyState = 3;
    },
  } as unknown as WebSocket;
  const app = createHttpApplication({
    ...environment(),
    origin: 'https://voice.test',
    authKey: () => 'secret café',
    webSocket(url, protocols) {
      assert.equal(url, 'wss://voice.test/api/v1/realtime/ws');
      assert.equal(protocols[0], 'vocal-realtime');
      assert.ok(protocols[1].startsWith('vocal-auth.'));
      return socket;
    },
  });
  const capture = app.startLive(
    { schema_version: 'realtime-config-v1', model: 'small' },
    (event) => events.push(event.type),
    { mode: 'hold', label: 'Practice' },
  );
  socket.onopen!(new Event('open'));
  assert.equal(JSON.parse(sent[0] as string).finalize.mode, 'hold');
  assert.equal(capture.isOpen(), true);
  capture.sendAudio(new ArrayBuffer(4));
  capture.stop();
  assert.equal(JSON.parse(sent[2] as string).type, 'stop');
  socket.onmessage!(
    new MessageEvent('message', { data: JSON.stringify({ type: 'packet_batch', packets: null }) }),
  );
  assert.deepEqual(events, ['error']);
  assert.equal(capture.isOpen(), false);
  assert.throws(() => capture.sendAudio(new ArrayBuffer(4)), ApplicationError);
});
