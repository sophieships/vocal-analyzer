// jsdom harness for the Studio's notices and reading states (web/app/studio/studio-notices.ts),
// driven the way app.ts drives them:
//   1. the followed job: "Analyzing take.wav" with each phase as its caption, Cancel only where
//      the page can stop the job, the analyzer download in its caption, and nothing once it ends;
//   2. a failed job: "Couldn't finish take.wav" with the reason, Try again only for a retryable
//      code, and Delete; a cancelled job is a warning;
//   3. the open reading: a missing id is an Empty state with Library, offline and other load
//      failures are notices with Try again, missing parts are one warning;
//   4. ordering, Dismiss, and where focus goes;
//   5. the loading skeleton and the declined-download state.
//
// Usage: node studio_status.mjs   (no args; prints "OK" on success)

import { dirname, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import assert from 'node:assert';

import { JSDOM } from 'jsdom';

import { bundleModule } from './module-entry.mjs';

const HERE = dirname(fileURLToPath(import.meta.url));
const STATIC_DIR = resolve(HERE, '..', '..', 'src/vocal_analyzer/web/static');
const bundle = (
  await bundleModule(
    {
      contents: [
        "export {studioNotices, readingSkeleton, readingDeclined} from './web/app/studio/studio-notices';",
        "export {ApplicationError} from './web/app/application/contracts';",
      ].join('\n'),
    },
    'noticesModule'
  )
).toString();

function fresh() {
  const dom = new JSDOM(
    '<!doctype html><html><body><button id="elsewhere">x</button><div id="studio-notices"></div></body></html>',
    { url: pathToFileURL(STATIC_DIR).href, runScripts: 'dangerously', pretendToBeVisual: true }
  );
  const script = dom.window.document.createElement('script');
  script.textContent = bundle;
  dom.window.document.body.appendChild(script);
  const doc = dom.window.document;
  const slot = doc.getElementById('studio-notices');
  const calls = [];
  const notices = dom.window.noticesModule.studioNotices(slot, {
    retry: (id, name) => calls.push('retry ' + id + ' ' + name),
    remove: (id, name) => calls.push('delete ' + id + ' ' + name),
    cancel: () => calls.push('cancel'),
  });
  let download = () => {};
  notices.followRuntimeDownload({
    watchRuntimeDownload(listener) {
      download = listener;
      return () => {};
    },
  });
  return {
    window: dom.window,
    doc,
    slot,
    notices,
    calls,
    modules: dom.window.noticesModule,
    download: (p) => download(p),
  };
}

// Each notice as [kind, title, caption, action labels].
function read(slot) {
  return [...slot.children].map((node) => [
    [...node.classList]
      .find((c) => c.startsWith('va-notice--') || c === 'va-empty')
      ?.replace('va-notice--', ''),
    node.querySelector('.va-notice__title, .va-empty__title')?.textContent,
    node.querySelector('.va-notice__caption, .va-empty__body')?.textContent ?? null,
    [...node.querySelectorAll('button')].map((b) => b.textContent),
  ]);
}
const press = (slot, label) =>
  [...slot.querySelectorAll('button')].find((b) => b.textContent === label).click();
const flush = () => new Promise((r) => setTimeout(r, 0));

async function followedJob() {
  const { slot, notices, calls, download } = fresh();
  notices.follow('take.wav', 'Saving the recording…', { cancellable: false });
  assert.deepStrictEqual(read(slot), [
    ['progress', 'Analyzing take.wav', 'Saving the recording…', []],
  ]);
  notices.follow('take.wav', 'Waiting for the analyzer to start…', { cancellable: true });
  assert.deepStrictEqual(read(slot), [
    ['progress', 'Analyzing take.wav', 'Waiting for the analyzer to start…', ['Cancel']],
  ]);
  const captions = {
    queued: 'Waiting for the analyzer to start…',
    loading: 'Starting the analyzer…',
    transcribing: 'Transcribing the recording…',
    analyzing: 'Analyzing the recording…',
    extract_formants: 'Analyzing the recording…',
  };
  for (const [phase, caption] of Object.entries(captions)) {
    notices.step({
      phase,
      fraction: 0.5,
      message: 'Extracting pitch, formants, HNR...',
      filename: 'take.wav',
    });
    assert.strictEqual(read(slot)[0][2], caption, phase);
  }
  notices.step('Connection interrupted. Reconnecting…');
  assert.strictEqual(read(slot)[0][2], 'Connection interrupted. Reconnecting…');

  download({
    state: 'downloading',
    id: 'runtime',
    receivedBytes: 5_000_000,
    totalBytes: 25_000_000,
  });
  assert.deepStrictEqual(read(slot), [
    [
      'progress',
      'Analyzing take.wav',
      'Downloading the analyzer, once: 5.0 MB of 25 MB',
      ['Cancel'],
    ],
  ]);
  download({
    state: 'installed',
    id: 'runtime',
    receivedBytes: 25_000_000,
    totalBytes: 25_000_000,
  });
  assert.strictEqual(
    read(slot)[0][2],
    'Connection interrupted. Reconnecting…',
    'the step returns after the download'
  );

  press(slot, 'Cancel');
  notices.setCancelBusy(true);
  assert.deepStrictEqual(calls, ['cancel']);
  assert.strictEqual(
    slot.querySelector('button').getAttribute('aria-disabled'),
    'true',
    'Cancel is busy while it is sent'
  );
  notices.done();
  assert.deepStrictEqual(read(slot), [], 'nothing shows once the job ends');

  // Re-analysis names its verb. A download with no job followed is the consent's (runtime-consent.ts),
  // so these notices add none.
  notices.follow('Oct 9', 'Waiting for the analyzer to start…', {
    verb: 'Re-analyzing',
    cancellable: false,
  });
  assert.deepStrictEqual(read(slot), [
    ['progress', 'Re-analyzing Oct 9', 'Waiting for the analyzer to start…', []],
  ]);
  notices.done();
  download({
    state: 'downloading',
    id: 'runtime',
    receivedBytes: 1_000_000,
    totalBytes: 25_000_000,
  });
  assert.deepStrictEqual(read(slot), []);
}

function failedJob() {
  const failures = [
    [
      'INTERRUPTED',
      'error',
      "Couldn't finish take.wav",
      'The analysis was interrupted. The recording is saved, so you can retry the analysis.',
      ['Try again', 'Delete'],
    ],
    [
      'ENGINE_ERROR',
      'error',
      "Couldn't finish take.wav",
      'The analysis failed. The recording is saved, so you can retry the analysis.',
      ['Try again', 'Delete'],
    ],
    [
      'PACKAGE_FAILURE',
      'error',
      "Couldn't finish take.wav",
      'The analyzer could not be downloaded or started. Check the connection, then retry.',
      ['Try again', 'Delete'],
    ],
    [
      'INVALID_AUDIO',
      'error',
      "Couldn't finish take.wav",
      'This recording cannot be analyzed. It may be empty, silent, shorter than one second, or in a format the analyzer cannot read.',
      ['Delete'],
    ],
    [
      'STORAGE_QUOTA',
      'error',
      "Couldn't finish take.wav",
      'Storage is full. Export recordings, then delete recordings or downloaded models to free space.',
      ['Delete'],
    ],
    [
      'CONNECTION_LOST',
      'error',
      "Couldn't finish take.wav",
      'Lost connection to the analyzer. Reload the page to see the result.',
      ['Delete'],
    ],
    [
      'CANCELLED',
      'warning',
      'Stopped analyzing take.wav',
      'Analysis canceled. The recording is saved, so you can retry the analysis.',
      ['Try again', 'Delete'],
    ],
  ];
  for (const [code, kind, title, caption, actions] of failures) {
    const { slot, notices, doc } = fresh();
    notices.follow('take.wav', 'Analyzing the recording…', { cancellable: true });
    notices.failed('job-1', { code, message: 'Traceback (most recent call last): boom' });
    assert.deepStrictEqual(read(slot), [[kind, title, caption, actions]], code);
    assert.strictEqual(
      slot.firstElementChild.getAttribute('role'),
      kind === 'error' ? 'alert' : 'status',
      code
    );
    // Cancel, which had focus's place, is gone: focus moves to the notice's first action.
    assert.strictEqual(doc.activeElement.textContent, actions[0], code + ' focus');
  }
  const { slot, notices, calls } = fresh();
  notices.follow('take.wav', 'Analyzing the recording…', { cancellable: true });
  notices.failed('job-7', { code: 'ENGINE_ERROR' });
  press(slot, 'Try again');
  assert.deepStrictEqual(read(slot), [], 'Try again clears the notice');
  notices.failed('job-8', undefined);
  assert.deepStrictEqual(read(slot), [
    [
      'error',
      "Couldn't finish the recording",
      'The analysis failed. The recording is saved, so you can retry the analysis.',
      ['Try again', 'Delete'],
    ],
  ]);
  press(slot, 'Delete');
  assert.deepStrictEqual(calls, ['retry job-7 take.wav', 'delete job-8 the recording']);
  assert.deepStrictEqual(read(slot), []);
}

async function openReading() {
  const { slot, notices, calls, doc, window, modules } = fresh();
  const missing = notices.unopened(
    new modules.ApplicationError('NOT_FOUND', 'Session not found', 404),
    's1.wav',
    () => calls.push('retry'),
    () => calls.push('library')
  );
  slot.after(missing);
  await flush();
  assert.deepStrictEqual(
    read(slot),
    [],
    'the Empty state stands in for the reading; the slot shows nothing'
  );
  assert.strictEqual(
    missing.querySelector('.va-empty__title').textContent,
    "This recording isn't in your library"
  );
  assert.strictEqual(
    missing.querySelector('.va-empty__body').textContent,
    "Its link names a recording that isn't saved here."
  );
  assert.strictEqual(doc.activeElement.textContent, 'Recordings', 'focus moves to Recordings');
  doc.activeElement.click();
  assert.deepStrictEqual(calls, ['library']);

  assert.strictEqual(
    notices.unopened(
      new window.Error('Failed to fetch'),
      's1.wav',
      () => calls.push('retry'),
      () => {}
    ),
    null
  );
  assert.deepStrictEqual(read(slot), [
    ['error', "Couldn't open s1.wav", 'Failed to fetch', ['Try again']],
  ]);
  Object.defineProperty(window.navigator, 'onLine', { configurable: true, get: () => false });
  notices.unopened(
    new window.Error('Failed to fetch'),
    's1.wav',
    () => calls.push('retry'),
    () => {}
  );
  assert.deepStrictEqual(read(slot), [
    ['offline', "You're offline", 's1.wav opens when the connection is back.', ['Try again']],
  ]);
  press(slot, 'Try again');
  assert.deepStrictEqual(calls, ['library', 'retry']);
  assert.deepStrictEqual(read(slot), []);

  notices.missingParts(['Timeline unavailable: No timeline data.']);
  assert.deepStrictEqual(read(slot), [['warning', 'Part of this reading is missing', null, []]]);
  notices.missingParts([
    'Timeline unavailable: No timeline data.',
    'Transcription unavailable for this recording.',
  ]);
  assert.deepStrictEqual(read(slot), [
    ['warning', 'Two parts of this reading are missing', null, []],
  ]);
  assert.deepStrictEqual(
    [...slot.querySelectorAll('li')].map((li) => li.textContent),
    ['Timeline unavailable: No timeline data.', 'Transcription unavailable for this recording.']
  );
  notices.missingParts([]);
  assert.deepStrictEqual(read(slot), []);
  notices.missingParts(['Summary unavailable: boom']);
  notices.clearReading();
  assert.deepStrictEqual(read(slot), []);
}

function orderDismissFocus() {
  const { slot, notices, doc } = fresh();
  notices.missingParts(['Summary unavailable: boom']);
  notices.follow('take.wav', 'Analyzing the recording…', { cancellable: false });
  notices.warn('1 of 3 files skipped', 'Only WAV, MP3, AIFF, M4A and FLAC files can be analyzed.');
  assert.deepStrictEqual(
    read(slot).map((n) => n[1]),
    ['Analyzing take.wav', '1 of 3 files skipped', 'Part of this reading is missing'],
    'progress first, then warnings, newest first'
  );
  const elsewhere = doc.getElementById('elsewhere');
  elsewhere.focus();
  notices.problem("Couldn't delete s1.wav", 'Disk is full');
  const appSlot = doc.getElementById('app-error-notice');
  assert.deepStrictEqual(read(appSlot), [
    ['error', "Couldn't delete s1.wav", 'Disk is full', ['Dismiss']],
  ]);
  assert.deepStrictEqual(read(slot), [
    ['progress', 'Analyzing take.wav', 'Analyzing the recording…', []],
    ['warning', 'Part of this reading is missing', null, []],
  ]);
  assert.strictEqual(doc.activeElement, elsewhere);
  press(appSlot, 'Dismiss');
  assert.equal(doc.querySelector('[role="alert"]'), null);
  assert.deepStrictEqual(
    read(slot).map((n) => n[1]),
    ['Analyzing take.wav', 'Part of this reading is missing']
  );
  elsewhere.remove();
  notices.problem("Couldn't play the recording", 'NotAllowedError');
  assert.strictEqual(
    doc.activeElement.textContent,
    'Dismiss',
    'focus moves to a new error when the focused control left'
  );
}

async function loadingAndDeclined() {
  const { doc, modules } = fresh();
  const sk = modules.readingSkeleton('s1.wav');
  assert.strictEqual(sk.querySelector('.va-visually-hidden').textContent, 'Loading s1.wav');
  let asked = 0;
  const declined = modules.readingDeclined(() => {
    asked += 1;
  });
  doc.body.append(declined);
  await flush();
  assert.deepStrictEqual(read(doc.body).slice(-1), [
    [
      'warning',
      'This reading opens with the analyzer',
      'The analyzer downloads once, then stays in this browser.',
      ['Download and open'],
    ],
  ]);
  assert.strictEqual(doc.activeElement.textContent, 'Download and open');
  doc.activeElement.click();
  assert.strictEqual(asked, 1);
}

try {
  await followedJob();
  failedJob();
  await openReading();
  orderDismissFocus();
  await loadingAndDeclined();
  process.stdout.write('OK\n');
} catch (err) {
  process.stderr.write(`harness failed: ${err.stack || err.message}\n`);
  process.exit(1);
}
