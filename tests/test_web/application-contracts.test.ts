import { invalidPracticeDetails, practiceRecord } from './practice-record-fixture';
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
    const frames = fixture.responses[`/api/v1/jobs/${fixture.jobId}/events`]
      .split('\n\n')
      .filter(Boolean);
    const progress = frames.find((frame) => frame.startsWith('event: snapshot'))!;
    validate('JobProgress', JSON.parse(progress.split('data: ')[1]));
    assert.ok(calls.length >= 9);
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

test('HTTP synthesis returns parameters and a WAV audio artifact', async () => {
  const params = { f0_hz: 200, formants_hz: [500, 1500, 2500, 3500, 4500],
    bandwidths_hz: [70, 100, 160, 200, 250], oq: 0.6, tilt_db: 0, ah_db: 0,
    duration_s: 1.5, provenance: [], vowel: null, measured_slope_db_per_oct: null };
  const app = createHttpApplication(environment(async (input, init) => {
    assert.equal(input, '/api/v1/synthesis/sketch');
    assert.equal(init?.method, 'POST');
    assert.deepEqual(JSON.parse(init!.body as string), { kind: 'target' });
    return Response.json({ params, wav_base64: btoa('RIFF') });
  }));
  const sketch = await app.synthesizeSketch({ kind: 'target' });
  assert.deepEqual(sketch.params, params);
  try {
    const blob = await (await fetch(sketch.audio.url)).blob();
    assert.equal(blob.type, 'audio/wav');
    assert.equal(await blob.text(), 'RIFF');
  } finally { sketch.audio.release(); }
  await assert.rejects(fetch(sketch.audio.url));
});

test('default transports send the stored access key on writes and explain a refusal', async (t) => {
  const calls: { input: RequestInfo | URL; init?: RequestInit }[] = [];
  Object.assign(globalThis, {
    window: {
      fetch: async (input: RequestInfo | URL, init?: RequestInit) => {
        calls.push({ input, init });
        return new Response('not json', { status: 401, statusText: 'Unauthorized' });
      },
      localStorage: { getItem: (key: string) => (key === 'va.remoteAuthKey' ? 'secret' : null) },
      location: { origin: 'http://localhost:8642' },
    },
  });
  t.after(() => { delete (globalThis as Record<string, unknown>).window; });
  const app = createHttpApplication();
  await assert.rejects(
    app.deleteSession('take 1'),
    (error) =>
      error instanceof ApplicationError &&
      error.status === 401 &&
      error.message ===
        'This server needs your access key on writes — set it in Settings → Remote access, then try again.',
  );
  assert.equal(calls[0].input, '/api/v1/sessions/take%201');
  assert.deepEqual(calls[0].init, { method: 'DELETE', headers: { 'X-Vocal-Auth': 'secret' } });
});

test('HTTP preference patches carry the last ETag and a stale tab gets a conflict', async () => {
  // One server with If-Match semantics, read and written by two tabs.
  let stored: Record<string, unknown> = { schema_version: 2 };
  let version = 1;
  const preconditions: (string | null)[] = [];
  const server: typeof fetch = async (_input, init) => {
    if (init?.method === 'PATCH') {
      const ifMatch = new Headers(init.headers).get('If-Match');
      preconditions.push(ifMatch);
      if (ifMatch !== null && ifMatch !== `"v${version}"`)
        return Response.json(
          { code: 'preferences_conflict', message: 'Preferences changed since this page read them.' },
          { status: 409 },
        );
      const patch = JSON.parse(init.body as string);
      stored = { ...stored, display: { ...(stored.display as object), ...patch.display } };
      version += 1;
    }
    return Response.json(stored, { headers: { ETag: `"v${version}"` } });
  };
  const first = createHttpApplication(environment(server));
  const second = createHttpApplication(environment(server));
  await first.getPreferences();
  await second.getPreferences();

  await first.patchPreferences({ display: { resonance_unit: 'vtl_cm' } });
  await assert.rejects(
    second.patchPreferences({ display: { default_timeline_zoom: 'full' } }),
    (error) =>
      error instanceof ApplicationError &&
      error.code === 'PREFERENCES_CONFLICT' &&
      error.status === 409,
  );
  assert.deepEqual(stored.display, { resonance_unit: 'vtl_cm' });

  await second.getPreferences();
  await second.patchPreferences({ display: { default_timeline_zoom: 'full' } });
  assert.deepEqual(stored.display, { resonance_unit: 'vtl_cm', default_timeline_zoom: 'full' });
  assert.deepEqual(preconditions, ['"v1"', '"v1"', '"v2"']);
});

test('a preferences read that answers after a patch does not replace the patch ETag', async () => {
  const preconditions: (string | null)[] = [];
  let releaseRead: () => void = () => {};
  const readHeld = new Promise<void>((resolve) => { releaseRead = resolve; });
  let reads = 0;
  const server: typeof fetch = async (_input, init) => {
    if (init?.method === 'PATCH') {
      preconditions.push(new Headers(init.headers).get('If-Match'));
      return Response.json({ schema_version: 2 }, { headers: { ETag: `"v${preconditions.length + 1}"` } });
    }
    reads += 1;
    if (reads === 2) await readHeld;
    return Response.json({ schema_version: 2 }, { headers: { ETag: '"v1"' } });
  };
  const tab = createHttpApplication(environment(server));
  await tab.getPreferences();

  const slowRead = tab.getPreferences();
  await tab.patchPreferences({ display: { resonance_unit: 'vtl_cm' } });
  releaseRead();
  await slowRead;
  await tab.patchPreferences({ display: { default_timeline_zoom: 'full' } });

  assert.deepEqual(preconditions, ['"v1"', '"v2"']);
});

for (const {name, fields} of invalidPracticeDetails) test(`practice contract rejects ${name}`, () => {
  assert.throws(() => validate('PracticeRecordCreate', {duration_seconds: 5, ...fields}), ApplicationError);
  assert.throws(() => validate('PracticeRecord', {...practiceRecord('invalid'), ...fields}), ApplicationError);
});
for (const level of [true, '3', 0, 5]) test(`chant level rejects ${JSON.stringify(level)}`, () => {
  assert.throws(() => validate('PreferencesPatch', {surface_display: {practice: {chant_level: level}}}), ApplicationError);
  assert.throws(() => validate('Preferences', {schema_version: 2, surface_display: {practice: {chant_level: level}}}), ApplicationError);
});

test('realtime contracts reject the malformed segments the Python worker rejects', () => {
  const exercise = defaults.exercises.feminine_reference.items[0];
  const config = { schema_version: 'realtime-config-v1', sample_rate_hz: 16000, channel_count: 1 };
  const sequence = { id: 'sequence', title: 'Sequence', end: 'stop', start: 'first', segments: [{ id: 'a' }] };
  const withSequence = (patch: object) => ({ ...config, exercise: { ...exercise, sequences: [{ ...sequence, ...patch }] } });
  assert.doesNotThrow(() => validate('RealtimeConfig', withSequence({})));
  assert.doesNotThrow(() => validate('RealtimeStart', withSequence({})));
  for (const patch of [
    { segments: [] },
    { segments: [{ id: 'a', extra: 1 }] },
    { segments: [{ id: 'a'.repeat(33) }] },
    { segments: [{ id: '' }] },
    { extra: 1 },
    { id: '' },
  ]) {
    assert.throws(() => validate('RealtimeConfig', withSequence(patch)), ApplicationError);
    assert.throws(() => validate('RealtimeStart', withSequence(patch)), ApplicationError);
  }
});

test('take context is a standalone contract and rejects nested unknown fields', () => {
  const context = JSON.parse(readFileSync('tests/fixtures/web/take_context.json', 'utf8'));
  assert.doesNotThrow(() => validate('TakeContext', context));
  context.feedback.extra = {start_s: NaN};
  for (const name of ['TakeContext', 'PracticeRecordCreate', 'PracticeRecord'] as const) {
    const payload = name === 'TakeContext' ? context : name === 'PracticeRecordCreate'
      ? {duration_seconds: 5, context} : {...practiceRecord('invalid'), context};
    assert.throws(() => validate(name, payload), ApplicationError);
  }
});


test('take context rejects an empty record id, a negative interval and an out-of-range chain step', () => {
  const context = JSON.parse(readFileSync('tests/fixtures/web/take_context.json', 'utf8'));
  assert.throws(() => validate('TakeContext', {...context, record_id: ''}), ApplicationError);
  assert.throws(() => validate('TakeContext', {...context, supplied: {...context.supplied, chain_step: 6}}), ApplicationError);
  const feedback = {...context.feedback, intervals: [{...context.feedback.intervals[0], start_s: -1}]};
  assert.throws(() => validate('TakeContext', {...context, feedback}), ApplicationError);
});

test('free practice context validates without an exercise or score method', () => {
  const context = JSON.parse(readFileSync('tests/fixtures/web/take_context_free.json', 'utf8'));
  assert.doesNotThrow(() => validate('TakeContext', context));
});

test('take context requires an ISO timestamp with an offset', () => {
  const context = JSON.parse(readFileSync('tests/fixtures/web/take_context.json', 'utf8'));
  for (const started_at of ['yesterday', '2026-10-19T10:00:00', '2026-10-19 10:00:00+07:00',
    '20261019T100000+0700', '2026-10-19T10:00:00+07', '2026-10-19T10:00+07:00']) {
    assert.throws(() => validate('TakeContext', {...context, started_at}), ApplicationError);
  }
  for (const started_at of ['2026-10-19T10:00:00Z', '2026-10-19T10:00:00.123+05:30']) {
    assert.doesNotThrow(() => validate('TakeContext', {...context, started_at}));
  }
});

test('v1 exercise definitions fail each browser boundary before dispatch', () => {
  const library = structuredClone(defaults.exercises.feminine_reference);
  assert.doesNotThrow(() => validate('ExerciseLibrary', library));
  library.items[0].schema_version = 'exercise-definition-v1' as never;
  assert.throws(() => validate('ExerciseLibrary', library), ApplicationError);
  for (const name of ['RealtimeStart', 'RealtimeConfig'] as const) {
    const config = {schema_version: 'realtime-config-v1', sample_rate_hz: 48000,
      exercise: library.items[0]};
    assert.doesNotThrow(() => validate(name, {...config, exercise: {...config.exercise,
      schema_version: 'exercise-definition-v2'}}));
    assert.throws(() => validate(name, config), ApplicationError);
  }
});

test('native analysis availability accepts completed jobs, reports absence, and propagates read failures', async () => {
  for (const status of [200, 404, 503]) {
    const app = createHttpApplication(environment(async () => Response.json(
      status === 200 ? {id: 'completed', status: 'done'} : {code: 'read_failed', message: 'unavailable'}, {status},
    )));
    if (status === 503) await assert.rejects(app.hasAnalysis('completed'), {status: 503});
    else if (status === 200) assert.equal(await app.hasAnalysis('completed'), true);
    else assert.equal(await app.hasAnalysis('completed'), false);
  }
});
