import assert from 'node:assert';

import { defaultBootBodies, jsonResponse } from './boot-fetch.mjs';
import { sessionPayload, summary } from './studio_app_fixture.mjs';
import {
  FakeServer,
  TWO,
  boot,
  chooseFile,
  drain,
  hidden,
  libRow,
  libraryPage,
  notices,
  openSessions,
  operationError,
  setHash,
  undoBar,
} from './studio_app_harness.mjs';

// An upload sends the saved analysis settings with the file, follows the job's
// event stream through a transient drop, loads the finished result, reloads
// the library, and Re-analyze sends the same settings.
export async function uploadFollowsJobEvents() {
  const server = new FakeServer(TWO);
  const settings = { pitch_floor: 90, pitch_ceiling: 400 };
  server.handlers.push(async (method, path) => {
    if (method === 'GET' && path === '/api/v1/config') {
      return jsonResponse({ ...defaultBootBodies().config, analysis_settings: settings });
    }
    if (method === 'POST' && path === '/api/v1/jobs') return jsonResponse({ job_id: 'up1' });
    if (method === 'GET' && path === '/api/v1/sessions/up1') {
      return jsonResponse({ ...sessionPayload('up1'), filename: 'take.wav', has_audio: true });
    }
    if (method === 'HEAD' && path === '/api/v1/sessions/up1/audio')
      return new Response(null, { status: 200 });
    if (method === 'POST' && path === '/api/v1/sessions/up1/jobs')
      return jsonResponse({ job_id: 'up2' });
    return undefined;
  });
  const { window, doc, sources } = await boot(server, {}, 'progress');
  chooseFile(window, doc.getElementById('file-input'), 'take.wav');
  await drain();
  assert.strictEqual(window.location.hash, '#recordings', 'an upload opens Recordings');
  assert.deepStrictEqual(server.bodies('POST', '/api/v1/jobs'), [
    { pitch_floor: '90', pitch_ceiling: '400', file: 'take.wav' },
  ]);
  assert.deepStrictEqual(
    sources.map((s) => s.url),
    ['/api/v1/jobs/up1/events']
  );
  assert.deepStrictEqual(notices(doc), [
    ['progress', 'Analyzing take', 'Waiting for the analyzer to start…', []],
  ]);

  // The engine's phase and message never reach the screen.
  sources[0].emit(
    'progress',
    JSON.stringify({
      phase: 'analyzing',
      fraction: 0.7,
      message: 'Extracting pitch, formants, HNR...',
      filename: 'take.wav',
    })
  );
  await drain();
  assert.deepStrictEqual(notices(doc), [
    ['progress', 'Analyzing take', 'Analyzing the recording…', []],
  ]);

  sources[0].emit('error', undefined);
  await drain();
  assert.deepStrictEqual(notices(doc), [
    ['progress', 'Analyzing take', 'Analyzing the recording…', []],
  ]);
  assert.strictEqual(sources[0].closed, false, 'a transient drop keeps the stream and its step');

  sources[0].emit('done', JSON.stringify({ job_id: 'up1' }));
  await drain();
  assert.strictEqual(
    server.count('GET', '/api/v1/sessions/up1'),
    1,
    'the finished recording opens'
  );
  assert.strictEqual(window.location.hash, '#recordings/up1', 'at its own address');
  assert.deepStrictEqual(notices(doc), [], 'the notice goes once the reading opens');
  assert.strictEqual(doc.getElementById('reading-name').textContent, 'take');

  doc.getElementById('reanalyze-btn').click();
  await drain();
  assert.deepStrictEqual(server.bodies('POST', '/api/v1/sessions/up1/jobs'), [
    { pitch_floor: '90', pitch_ceiling: '400' },
  ]);
  assert.strictEqual(sources.at(-1).url, '/api/v1/jobs/up2/events');
  assert.deepStrictEqual(
    notices(doc),
    [['progress', 'Re-analyzing take', 'Waiting for the analyzer to start…', []]],
    'a re-analysis is followed above the reading'
  );
  assert.ok(
    !hidden(doc.getElementById('main-content')),
    'the reading stays while it is analyzed again'
  );
  assert.strictEqual(
    doc.getElementById('reanalyze-btn').getAttribute('aria-disabled'),
    'true',
    'Re-analyze waits for the running one'
  );
}

// A failed analysis reads as a sentence instead of the server's message. Retry is offered for
// a retryable code and runs the job again; a recording that cannot be analyzed gets no Retry.
export async function jobFailureStatus() {
  const server = new FakeServer(TWO);
  server.handlers.push(async (method, path) => {
    if (method === 'POST' && path === '/api/v1/jobs') return jsonResponse({ job_id: 'up1' });
    if (method === 'POST' && path === '/api/v1/jobs/up1/analyze')
      return jsonResponse({ job_id: 'up1' });
    return undefined;
  });
  const { window, doc, sources, expireUndo } = await boot(server);
  const press = (label) =>
    [...doc.querySelectorAll('#studio-notices button')]
      .find((b) => b.textContent === label)
      .click();
  chooseFile(window, doc.getElementById('file-input'), 'take.wav');
  await drain();
  sources[0].emit(
    'error',
    JSON.stringify({ code: 'job_not_complete', message: 'Analysis failed: ValueError: bad' })
  );
  await drain();
  assert.deepStrictEqual(
    notices(doc),
    [
      [
        'error',
        "Couldn't finish take",
        'The analysis failed. The recording is saved, so you can retry the analysis.',
        ['Try again', 'Delete'],
      ],
    ],
    'a failed analysis names the take, the reason, Try again and Delete'
  );
  assert.strictEqual(doc.activeElement.textContent, 'Try again', 'focus moves to Try again');

  press('Try again');
  await drain();
  assert.strictEqual(
    server.count('POST', '/api/v1/jobs/up1/analyze'),
    1,
    'Try again runs the job again'
  );
  assert.deepStrictEqual(
    sources.map((s) => s.url),
    ['/api/v1/jobs/up1/events', '/api/v1/jobs/up1/events']
  );
  sources[1].emit(
    'progress',
    JSON.stringify({ phase: 'queued', fraction: 0, message: 'queued', filename: 'take.wav' })
  );
  await drain();
  assert.deepStrictEqual(
    notices(doc),
    [['progress', 'Analyzing take', 'Waiting for the analyzer to start…', []]],
    'progress replaces the failure'
  );

  sources[1].emit(
    'error',
    JSON.stringify({ code: 'INVALID_AUDIO', message: 'Recording is empty and cannot be analyzed.' })
  );
  await drain();
  assert.deepStrictEqual(
    notices(doc),
    [
      [
        'error',
        "Couldn't finish take",
        'This recording cannot be analyzed. It may be empty, silent, shorter than one second, or in a format the analyzer cannot read.',
        ['Delete'],
      ],
    ],
    'a recording that cannot be analyzed offers Delete only'
  );
  press('Delete');
  await drain();
  assert.deepStrictEqual(notices(doc), [], 'Delete clears the notice');
  assert.strictEqual(
    undoBar(doc).querySelector('.va-undo__text').textContent,
    'Deleted take',
    'Delete offers Undo'
  );
  await expireUndo();
  assert.strictEqual(
    server.count('DELETE', '/api/v1/sessions/up1'),
    1,
    'Delete removes the failed take'
  );
}

// The upload's notices name the recording the way every surface does: the file name without
// its audio extension, keeping the dots inside it. A save that fails says so by that name.
export async function uploadNoticesNameTheRecording() {
  const server = new FakeServer(TWO);
  let saves = 0;
  server.handlers.push(async (method, path) => {
    if (method !== 'POST' || path !== '/api/v1/jobs') return undefined;
    saves += 1;
    return saves === 1
      ? jsonResponse({ job_id: 'up1' })
      : operationError(500, 'DATABASE_ERROR', 'Database is locked');
  });
  const { window, doc } = await boot(server);
  chooseFile(window, doc.getElementById('file-input'), '2026.05.28.read_aloud.flac');
  await drain();
  assert.deepStrictEqual(notices(doc), [
    ['progress', 'Analyzing 2026.05.28.read_aloud', 'Waiting for the analyzer to start…', []],
  ]);

  chooseFile(window, doc.getElementById('file-input'), 'evening take.m4a');
  await drain();
  assert.deepStrictEqual(
    notices(doc).map((n) => n[1]),
    ["Couldn't save evening take"],
    'a failed save names the recording without its extension'
  );
}

// An upload that finishes while the person opens a row leaves their row open, whichever answers
// first, and Re-analyze runs on the row they opened.
export async function uploadDoneRacesARowPress() {
  for (const order of ['job answers last', 'row answers last']) {
    const server = new FakeServer(TWO);
    // The answer that comes last waits until the case releases it.
    let release = () => {};
    const held = new Promise((r) => {
      release = r;
    });
    const last = order === 'job answers last' ? '/api/v1/sessions/up1' : '/api/v1/sessions/s1';
    server.handlers.push(async (method, path) => {
      if (method === 'GET' && path === last) await held;
      if (method === 'POST' && path === '/api/v1/jobs') return jsonResponse({ job_id: 'up1' });
      if (method === 'GET' && path === '/api/v1/sessions/s1')
        return jsonResponse({ ...sessionPayload('s1'), has_audio: true });
      if (method === 'HEAD' && path === '/api/v1/sessions/s1/audio')
        return new Response(null, { status: 200 });
      if (method === 'POST' && /^\/api\/v1\/sessions\/[^/]+\/jobs$/.test(path))
        return jsonResponse({ job_id: 'n1' });
      return undefined;
    });
    const { window, doc, sources } = await boot(server);
    chooseFile(window, doc.getElementById('file-input'), 'take.wav');
    await drain();
    const pressRow = async () => {
      libRow(doc, 's1').querySelector('.va-row__main').click();
      await drain();
    };
    if (order === 'job answers last') {
      sources[0].emit('done', JSON.stringify({ job_id: 'up1' }));
      await drain();
      await pressRow();
      release();
      await drain();
    } else {
      await pressRow();
      sources[0].emit('done', JSON.stringify({ job_id: 'up1' }));
      await drain();
      assert.notDeepStrictEqual(
        openSessions(doc),
        ['take'],
        `${order}: the upload does not open over the row being opened`
      );
      release();
      await drain();
    }
    assert.deepStrictEqual(
      openSessions(doc),
      ['s1'],
      `${order}: the row the person pressed stays open`
    );
    assert.strictEqual(window.location.hash, '#recordings/s1', order);
    doc.getElementById('reanalyze-btn').click();
    await drain();
    assert.strictEqual(
      server.count('POST', '/api/v1/sessions/s1/jobs'),
      1,
      `${order}: Re-analyze runs on s1`
    );
    assert.strictEqual(
      server.count('POST', '/api/v1/sessions/up1/jobs'),
      0,
      `${order}: and not on the upload`
    );
  }
}

// The server of one job, an upload (up1) or a re-analysis of s1 (n1), and its start from Recordings.
async function startJob(kind, options) {
  const server = new FakeServer({ ...TWO });
  const jobId = kind === 'upload' ? 'up1' : 'n1';
  server.handlers.push(async (method, path) => {
    if (method === 'POST' && /^\/api\/v1\/(sessions\/s1\/)?jobs$/.test(path))
      return jsonResponse({ job_id: jobId });
    if (method === 'GET' && path === '/api/v1/sessions/s1')
      return jsonResponse({ ...sessionPayload('s1'), has_audio: true });
    if (method === 'HEAD' && path === '/api/v1/sessions/s1/audio')
      return new Response(null, { status: 200 });
    return undefined;
  });
  const page = await boot(server, {}, 'recordings', options);
  if (kind === 'upload') chooseFile(page.window, page.doc.getElementById('file-input'), 'take.wav');
  else {
    await setHash(page.window, 'recordings/s1');
    page.doc.getElementById('reanalyze-btn').click();
  }
  await drain();
  const stream = page.sources.at(-1);
  assert.strictEqual(stream.url, `/api/v1/jobs/${jobId}/events`, `the ${kind} runs`);
  const end = async (outcome) => {
    if (outcome === 'done') {
      server.library = { items: [summary(jobId, '2026-06-03T10:00:00Z'), ...TWO.items] };
      stream.emit('done', JSON.stringify({ job_id: jobId }));
    } else stream.emit('error', JSON.stringify({ code: 'ANALYSIS_FAILED', message: 'No voice' }));
    await drain();
  };
  return { ...page, server, jobId, end };
}

// A job that ends while Practice shows leaves Practice open, where a take may be recording,
// whether it finished or failed. Recordings then lists the finished recording and follows nothing.
export async function jobEndsBehindPractice() {
  for (const kind of ['upload', 're-analysis']) {
    for (const outcome of ['done', 'error']) {
      const { window, doc, jobId, end } = await startJob(kind);
      await setHash(window, 'practice');
      await end(outcome);
      const what = `${kind}, ${outcome}`;
      assert.strictEqual(window.location.hash, '#practice', `${what}: the address stays`);
      assert.ok(!hidden(doc.getElementById('practice-view')), `${what}: Practice stays open`);
      await setHash(window, 'recordings');
      assert.ok(libraryPage(doc), `${what}: Recordings opens its library`);
      assert.strictEqual(!!libRow(doc, jobId), outcome === 'done', `${what}: the library's row`);
      assert.ok(
        !notices(doc).some(([, title]) => /^(Analyzing|Re-analyzing) /.test(title)),
        `${what}: no notice follows the ended job`
      );
      await setHash(window, 'recordings/s2');
      assert.deepStrictEqual(openSessions(doc), ['s2'], `${what}: a recording opens`);
    }
  }
}

// A finished re-analysis deletes its source, so Back from Practice to the source's address opens the
// recording that replaced it, not a recording that is gone.
export async function backOpensTheReplacement() {
  const { window, doc, server, end } = await startJob('re-analysis');
  await setHash(window, 'practice');
  server.handlers.unshift(async (method, path) =>
    method === 'GET' && path === '/api/v1/sessions/n1'
      ? jsonResponse({ ...sessionPayload('n1'), has_audio: true })
      : method === 'GET' && path === '/api/v1/sessions/s1'
        ? operationError(404, 'session_not_found')
        : undefined
  );
  await end('done');
  await setHash(window, 'recordings/s1');
  assert.strictEqual(window.location.hash, '#recordings/n1', 'the address follows');
  assert.deepStrictEqual(openSessions(doc), ['n1'], 'the replacement opens');
}

// From 1024 px a library with nothing open opens its latest recording, but not over an upload it
// follows: coming back while the upload runs shows its notice, and its recording when it finishes.
export async function returningKeepsTheUpload() {
  const { window, doc, end } = await startJob('upload', { wide: true });
  await setHash(window, 'practice');
  await setHash(window, 'recordings');
  assert.deepStrictEqual(
    notices(doc).map(([, title]) => title),
    ['Analyzing take'],
    'the upload is still followed'
  );
  assert.strictEqual(window.location.hash, '#recordings', 'no other recording opens');
  await end('done');
  assert.strictEqual(window.location.hash, '#recordings/up1', 'the finished upload opens');
}
