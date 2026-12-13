// jsdom harness for Studio's Compare (web/app/studio/compare.ts).
//
// Usage: node compare_render.mjs
// Renders the compare view directly (no full app boot) into a minimal DOM and asserts its
// header, transport, overlay and "What moved" rows. Prints "OK" on success; throws (non-zero
// exit) on the first failed assertion.
//
// Run under `node --import tsx --import ./worker-url.mjs`, it points the global window and
// document at a fresh jsdom window, requires compare.ts and drives compare.render(model) with a
// canned model. Each take's audio is captured as it is made, so the harness can report its
// metadata and playback state.

import assert from 'node:assert';
import { createRequire } from 'node:module';
const require = createRequire(import.meta.url);
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

import { JSDOM, VirtualConsole } from 'jsdom';

import { installMediaStubs } from './media-stubs.mjs';

const HERE = dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = resolve(HERE, '..', '..');

const virtualConsole = new VirtualConsole();
let sawError = false;
virtualConsole.on('jsdomError', (err) => {
  sawError = true;
  process.stderr.write(`[jsdom] ${err.message}\n`);
});
virtualConsole.on('error', (...a) => {
  sawError = true;
  process.stderr.write(`[console.error] ${a.map(String).join(' ')}\n`);
});

const dom = new JSDOM(
  '<!doctype html><html><body><main id="dashboard-main"><section id="detail-pane"></section></main></body></html>',
  {
    url: 'http://localhost/index.html', // routes.ts calls replaceState, which jsdom refuses on file:
    runScripts: 'dangerously',
    pretendToBeVisual: true,
    virtualConsole,
  }
);
const { window } = dom;
// A frame runs at once, so paints land in order; one asked for from inside a frame (a playing
// take's frame loop) runs 16 ms later, or the loop would never return.
let inFrame = false;
window.requestAnimationFrame = (cb) => {
  if (inFrame) return window.setTimeout(() => cb(16), 16);
  inFrame = true;
  try {
    cb(0);
  } finally {
    inFrame = false;
  }
  return 0;
};
// Every canvas call and style assignment, in order, so a test can read what was painted.
const canvasCalls = [];
window.HTMLCanvasElement.prototype.getContext = function () {
  return new Proxy(
    {},
    {
      get:
        (_t, name) =>
        (...args) => {
          canvasCalls.push([name, args]);
        },
      set: (_t, name, value) => {
        canvasCalls.push(['=' + name, [value]]);
        return true;
      },
    }
  );
};
window.HTMLCanvasElement.prototype.getBoundingClientRect = function () {
  return { width: 720, height: 252, left: 0, right: 720, top: 0, bottom: 252 };
};
// jsdom leaves HTMLMediaElement play/pause/load unimplemented. Stub them so playback calls are
// deterministic and don't trip the error guard; every Audio the view makes is kept in `made`.
const media = installMediaStubs(window);
const plays = (audio) => media.played.filter((element) => element === audio).length;
window.HTMLMediaElement.prototype.load = function () {};
const made = [];
function Audio() {
  const audio = new window.Audio();
  let time = 0;
  Object.defineProperty(audio, 'currentTime', {
    configurable: true,
    get: () => time,
    set: (t) => {
      time = t;
    },
  });
  made.push(audio);
  return audio;
}
function loaded(audio, duration) {
  Object.defineProperty(audio, 'duration', { configurable: true, value: duration });
  audio.dispatchEvent(new window.Event('loadedmetadata'));
}

Object.assign(globalThis, {
  window,
  document: window.document,
  Audio,
  localStorage: window.localStorage,
  requestAnimationFrame: window.requestAnimationFrame,
  getComputedStyle: window.getComputedStyle.bind(window),
});
const { compare: Compare } = require(resolve(REPO_ROOT, 'web/app/studio/compare.ts'));
const { sessionModel } = require(resolve(REPO_ROOT, 'web/app/studio/session-model.ts'));
const { prefs } = require(resolve(REPO_ROOT, 'web/app/prefs.ts'));
const originalPrefsGet = prefs.get;
const flush = () => new Promise((r) => setTimeout(r, 0));

function metrics(pitchClass, resClass) {
  return [
    { key: 'f0', classification: pitchClass, value: 140 },
    { key: 'formant_dispersion', classification: resClass, value: 1100 },
  ];
}

const baseline = {
  sample_rate: 16000,
  setup_fingerprint: 'a'.repeat(32),
  effective_bandwidth_hz: 6500,
  noise_floor_dbfs: -50,
  estimated_snr_db: 30,
};
const model = {
  a: {
    id: 'sess-a',
    audio_info: baseline,
    title: 'Tuesday glide',
    dateLabel: 'Jun 24',
    durationSeconds: 30,
    headlines: { f0: 140, formant_dispersion: 1100, pitch_expressiveness: 2.5 },
    metrics: metrics('masculine', 'androgynous'),
    hasAudio: true,
    audioUrl: '/api/v1/sessions/sess-a/audio',
    timeline: {
      duration: 30,
      pitch_contour: [
        [0, 140],
        [10, 150],
        [20, null],
        [30, 160],
      ],
      formant_tracks: [
        [0, 500, 1500, 2700],
        [15, 520, 1520, 2720],
        [30, 540, 1540, 2740],
      ],
    },
    resonance: [
      [0, 1100],
      [15, 1100],
      [30, 1100],
    ],
    ranges: {
      pitch: {
        masculine: { low: 90, high: 155 },
        androgynous: { low: 140, high: 180 },
        feminine: { low: 165, high: 255 },
      },
      formant_dispersion: {
        masculine: { low: 850, high: 1200 },
        androgynous: { low: 1050, high: 1300 },
        feminine: { low: 1175, high: 1600 },
      },
    },
  },
  b: {
    id: 'sess-b',
    audio_info: baseline,
    title: 'Today glide',
    dateLabel: 'Jul 4',
    durationSeconds: 31,
    headlines: { f0: 160, formant_dispersion: 1090, pitch_expressiveness: 3.5 },
    metrics: metrics('androgynous', 'androgynous'),
    hasAudio: true,
    audioUrl: '/api/v1/sessions/sess-b/audio',
    timeline: {
      duration: 31,
      pitch_contour: [
        [0, 150],
        [10, 170],
        [20, 180],
        [31, 165],
      ],
      formant_tracks: [
        [0, 500, 1500, 2800],
        [15, 520, 1520, 2820],
        [31, 540, 1540, 2840],
      ],
    },
    resonance: [
      [0, 1150],
      [15, 1150],
      [31, 1150],
    ],
    ranges: {
      pitch: {
        masculine: { low: 90, high: 155 },
        androgynous: { low: 140, high: 180 },
        feminine: { low: 165, high: 255 },
      },
      formant_dispersion: {
        masculine: { low: 850, high: 1200 },
        androgynous: { low: 1050, high: 1300 },
        feminine: { low: 1175, high: 1600 },
      },
    },
  },
  targets: {
    pitch: { low: 165, high: 255 },
    resonance: { low: 1175, high: 1600 },
    expressiveness: { low: 3, high: 6 },
  },
  onClose() {
    model._closed = true;
  },
};

model.onReanalyze = (id) => {
  model._reanalyzed = id;
};
Compare.render(model);
assert.strictEqual(sawError, false, 'render produced no console/jsdom error');

const doc = window.document;
const section = doc.getElementById('studio-compare');
assert.strictEqual(
  section.parentElement.id,
  'dashboard-main',
  'mounted inside the Studio main column'
);
assert.ok(
  doc.getElementById('detail-pane').isConnected,
  'the single-session detail pane is left in place'
);
assert.strictEqual(
  doc.getElementById('dashboard-main').firstElementChild,
  section,
  'compare mounts above the detail pane'
);

// Header: the two takes by date, older first, and Close.
assert.strictEqual(section.querySelector('h1').textContent, 'Compare Jun 24 and Jul 4');
assert.strictEqual(doc.activeElement, section.querySelector('h1'), 'focus moves to the heading');
const buttonNamed = (label) =>
  [...section.querySelectorAll('button')].find((b) => b.textContent === label);
buttonNamed('Close').click();
assert.strictEqual(model._closed, true, 'Close leaves Compare');

// One Audio per take, each loading its own recording.
assert.deepStrictEqual(
  made.map((a) => a.src.replace(/^.*\/api/, '/api')),
  ['/api/v1/sessions/sess-a/audio', '/api/v1/sessions/sess-b/audio']
);
const play = section.querySelector(".va-player__play, [aria-label='Play']");
assert.strictEqual(play.disabled, true, "play waits for the newer take's audio");
loaded(made[0], 30);
loaded(made[1], 31);
await flush();
assert.strictEqual(play.disabled, false, 'the newer take can play once loaded');
assert.strictEqual(
  section.querySelector('.va-player__total').textContent,
  '0:31',
  'the transport shows the newer take'
);

// Hear Jun 24 / Hear Jul 4 keeps the place and resumes only if a take was playing.
const hear = [...section.querySelectorAll('[aria-label="Recording to hear"] button')];
assert.deepStrictEqual(
  hear.map((b) => [b.textContent, b.getAttribute('aria-pressed')]),
  [
    ['Hear Jun 24', 'false'],
    ['Hear Jul 4', 'true'],
  ]
);
play.click();
await flush();
made[1].currentTime = 15.5;
hear[0].click();
await flush();
assert.strictEqual(made[0].currentTime, 15, "Jun 24 seeks to Jul 4's place (half way)");
assert.strictEqual(plays(made[0]), 1, 'switching from a playing take resumes on the other');
assert.strictEqual(section.querySelector('.va-player__total').textContent, '0:30');
play.click();
await flush();
made[0].currentTime = 7.5;
hear[1].click();
await flush();
assert.strictEqual(made[1].currentTime, 7.75, "Jul 4 seeks to Jun 24's place (a quarter)");
assert.strictEqual(plays(made[1]), 1, 'switching from a paused take does not start playback');

// The overlay draws both takes in each lane's hue: the older (Jun 24) at the
// --chart-older-take-alpha of .45, the newer solid (the dark tokens: no stylesheet here).
const strokes = new Set(
  canvasCalls.filter(([name]) => name === '=strokeStyle').map(([, [value]]) => value)
);
for (const color of ['rgba(114,201,236,0.45)', '#72c9ec', 'rgba(229,192,98,0.45)', '#e5c062']) {
  assert.ok(
    strokes.has(color),
    `the overlay strokes ${color}; it stroked ${[...strokes].join(', ')}`
  );
}
const texts = canvasCalls.filter(([name]) => name === 'fillText').map(([, [text]]) => text);
assert.ok(
  texts.includes('Pitch (Hz)') && texts.includes('Resonance (F1–F3) in Hz'),
  `lane labels: ${texts}`
);
// The resonance lane's ticks, drawn after the pitch lane's label and before its own.
const resonanceTicks = (calls, label) => {
  const drawn = calls.filter(([name]) => name === 'fillText').map(([, [text]]) => text);
  return drawn.slice(drawn.indexOf('Pitch (Hz)') + 1, drawn.indexOf(label));
};
// The takes' series are 1100 and 1150 Hz: bounds padded 8 % to 1096–1154, ticks every 20 Hz.
assert.deepStrictEqual(resonanceTicks(canvasCalls, 'Resonance (F1–F3) in Hz'), [
  '1100',
  '1120',
  '1140',
]);
const legend = (title) =>
  [...section.querySelectorAll('section')]
    .find((n) => n.getAttribute('aria-label') === title)
    .querySelector('.va-legend, [class*=legend]').textContent;
assert.strictEqual(legend('Over the recording'), 'Jul 4Jun 24');
const paints = () => canvasCalls.filter(([name]) => name === 'setTransform').length;
const before = paints();
window.dispatchEvent(new window.Event('va-theme-change'));
assert.ok(paints() > before, 'a theme change repaints the canvas');

// What moved: the newer values, both dots, and deltas for pitch and resonance.
const rows = [...section.querySelectorAll('.va-compare__row')];
assert.deepStrictEqual(
  rows.map((r) => [
    r.querySelector('.bs-label').textContent,
    r.querySelector('.bs-value').textContent,
    r.querySelectorAll('.bs-dot').length,
    r.querySelectorAll('.bs-dot--older').length,
    r.querySelector('.va-delta')?.textContent ?? null,
  ]),
  [
    ['Pitch', '160 Hz', 2, 1, '20 Hz toward your band since Jun 24'],
    ['Resonance', '1090 Hz', 2, 1, 'steady since Jun 24'],
    ['Expressiveness', '3.5 ST', 2, 1, null],
  ]
);
assert.strictEqual(legend('What moved'), 'Jul 4Jun 24');

// A metric measured with a different method has no delta: the chip, the reason, and a
// Re-analyze of the older take.
Compare.render({
  ...model,
  a: { ...model.a, method_versions: { f0: '1' } },
  b: { ...model.b, method_versions: { f0: '2' } },
});
const changed = doc.querySelector('#studio-compare .va-compare__row[data-metric="pitch"]');
assert.strictEqual(changed.querySelector('.va-delta'), null, 'no delta across methods');
assert.strictEqual(changed.querySelector('.bs-dot--older'), null, 'no older dot across methods');
assert.strictEqual(
  changed.querySelector('.va-compare__method p').textContent,
  'The two recordings were measured with different analysis versions or settings.'
);
assert.match(changed.textContent, /^Pitch.*Method changed/);
[...changed.querySelectorAll('button')]
  .find((b) => b.textContent === 'Re-analyze Jun 24 the same way')
  .click();
assert.strictEqual(model._reanalyzed, 'sess-a');
assert.strictEqual(made.length, 4, 'a new render makes a fresh pair of takes');
loaded(made[2], 30);
loaded(made[3], 31);

// setBusy() disables the Re-analyze while it runs; clear() removes the section.
const same = () =>
  [...doc.querySelectorAll('#studio-compare button')].find((b) =>
    / the same way$/.test(b.textContent)
  );
Compare.setBusy(true);
assert.strictEqual(
  same().getAttribute('aria-disabled'),
  'true',
  'busy disables Re-analyze … the same way'
);
Compare.setBusy(false);
assert.notEqual(same().getAttribute('aria-disabled'), 'true');
Compare.clear();
assert.strictEqual(doc.getElementById('studio-compare'), null, 'clear() removes the section');

// With Settings' resonance unit at cm the resonance lane is drawn in cm: 1100 Hz is 15.91 cm and
// 1150 Hz is 15.22 cm (35000 / (2 × Hz)), padded to 15.16–15.97 with ticks every 0.2 cm. The
// axis inverts, so the newer take's higher spacing draws below the older take's line.
prefs.get = () => ({ display: { resonance_unit: 'vtl_cm' } });
canvasCalls.length = 0;
Compare.render(model);
assert.deepStrictEqual(resonanceTicks(canvasCalls, 'Resonance (F1–F3) in cm'), [
  '15.2',
  '15.4',
  '15.6',
  '15.8',
]);
const firstY = (color) => {
  const start = canvasCalls.findIndex(
    ([name, [value]]) => name === '=strokeStyle' && value === color
  );
  return canvasCalls.slice(start).find(([name]) => name === 'moveTo')[1][1];
};
assert.ok(
  firstY('#e5c062') > firstY('rgba(229,192,98,0.45)'),
  'in cm the newer take (15.22 cm) draws below the older (15.91 cm)'
);
Compare.render({ ...model, b: { ...model.b, durationSeconds: 3.7, timeline: null } });
assert.strictEqual(
  doc.querySelector('#studio-compare [data-metric="pitch"] .va-delta').textContent,
  'steady since Jun 24',
  'a short recording paired with a longer one uses the short recording floor'
);
prefs.get = originalPrefsGet;

// Open a newer analysis beside a saved result whose pitch range predates the new method.
const older = sessionModel(
  'older-range',
  { label: 'Older range', result: { analysis: {}, metrics: [] } },
  null
);
const newer = sessionModel(
  'newer-range',
  {
    label: 'Newer range',
    result: { analysis: { analysis_method_version: { 'pitch.range': '2' } }, metrics: [] },
  },
  null
);
Compare.render({ ...model, a: older, b: newer });
const rangeNote = doc.querySelector('#studio-compare .va-compare__method:has(button)');
assert.match(rangeNote.textContent, /5th and 95th percentiles of voiced pitch/);
rangeNote.querySelector('button').click();
assert.strictEqual(model._reanalyzed, 'older-range');
Compare.clear();

// Resonance scale: steady below voiced-duration MDC95, relative % delta above it, and explicit withheld note.
Compare.render({
  ...model,
  a: {
    ...model.a,
    headlines: { ...model.a.headlines, resonance_scale: 1.0 },
    metrics: [
      ...model.a.metrics,
      { key: 'resonance_scale', value: 1.0, extras: { voiced_s: 7.6 } },
    ],
  },
  b: {
    ...model.b,
    headlines: { ...model.b.headlines, resonance_scale: 1.05 },
    metrics: [
      ...model.b.metrics,
      { key: 'resonance_scale', value: 1.05, extras: { voiced_s: 7.6 } },
    ],
  },
});
const rsSteady = doc.querySelector(
  '#studio-compare .va-compare__row[data-metric="resonance_scale"]'
);
assert.strictEqual(rsSteady.querySelector('.bs-label').textContent, 'Resonance scale');
assert.strictEqual(rsSteady.querySelector('.bs-value').textContent, '1.05×');
assert.match(rsSteady.querySelector('.va-delta').textContent, /steady since Jun 24/);

Compare.render({
  ...model,
  a: {
    ...model.a,
    headlines: { ...model.a.headlines, resonance_scale: 1.0 },
    metrics: [...model.a.metrics, { key: 'resonance_scale', value: 1.0, extras: { voiced_s: 32 } }],
  },
  b: {
    ...model.b,
    headlines: { ...model.b.headlines, resonance_scale: 1.05 },
    metrics: [
      ...model.b.metrics,
      { key: 'resonance_scale', value: 1.05, extras: { voiced_s: 32 } },
    ],
  },
});
const rsRow = doc.querySelector('#studio-compare .va-compare__row[data-metric="resonance_scale"]');
assert.match(rsRow.querySelector('.va-delta').textContent, /\+5\.0% brighter than Jun 24/);
Compare.render({
  ...model,
  a: {
    ...model.a,
    metrics: [
      ...model.a.metrics,
      {
        key: 'resonance_scale',
        value: null,
        extras: { unavailable_note: 'not enough speech variety (e.g. a sustained vowel)' },
      },
    ],
  },
  b: { ...model.b, headlines: { ...model.b.headlines, resonance_scale: 1.05 } },
});
const rsWithheld = doc.querySelector(
  '#studio-compare .va-compare__row[data-metric="resonance_scale"]'
);
assert.match(rsWithheld.textContent, /Withheld — Jun 24: not enough speech variety/);
Compare.clear();

for (const [change, reason, kind = 'changed'] of [
  [{ setup_fingerprint: null }, /same microphone/, 'unknown'],
  [null, /same microphone/, 'unknown'],
  [{ setup_fingerprint: null, noise_floor_dbfs: -35 }, /Background noise/],
  [{ setup_fingerprint: 'b'.repeat(32) }, /microphone/],
  [{ sample_rate: 32000 }, /sample rates/],
  [{ effective_bandwidth_hz: 4000 }, /high frequencies/],
  [{ noise_floor_dbfs: -35 }, /Background noise/],
  [{ estimated_snr_db: 15 }, /balance between voice/],
  [{}, null],
]) {
  Compare.render({
    ...model,
    a: {
      ...model.a,
      audio_info: baseline,
      headlines: { f0: 120, formant_dispersion: 960, resonance_scale: 1 },
    },
    b: {
      ...model.b,
      audio_info: change && { ...baseline, ...change },
      headlines: { f0: 190, formant_dispersion: 1220, resonance_scale: 0.92 },
    },
  });
  const moved = doc.querySelector('.va-compare__moved');
  if (reason) {
    assert.ok(moved.textContent.includes('Recording setup ' + kind));
    assert.match(moved.textContent, reason);
    assert.equal(moved.querySelectorAll('.va-delta').length, 0);
    assert.equal(moved.querySelectorAll('.bs-dot').length, 4);
    assert.deepEqual(
      [...doc.querySelectorAll('[aria-label="Recording to hear"] button')].map(
        (b) => b.textContent
      ),
      ['Hear Jun 24', 'Hear Jul 4']
    );
    for (const v of ['120 Hz', '190 Hz', '960 Hz', '1220 Hz', '1.00×', '0.92×'])
      assert.ok(moved.textContent.includes(v), v);
  } else {
    assert.equal(moved.querySelectorAll('.va-delta--inside').length, 2);
    assert.match(moved.textContent, /8.0% darker/);
  }
  Compare.clear();
}

for (const [a, b, target] of [
  ['1', '3', 'sess-a'],
  ['3', '1', 'sess-b'],
  ['2', '3', 'sess-a'],
  ['3', '2', 'sess-b'],
]) {
  Compare.render({
    ...model,
    a: { ...model.a, method_versions: { pitch_range: a } },
    b: { ...model.b, method_versions: { pitch_range: b } },
  });
  const note = doc.querySelector('.va-compare__moved .va-compare__method');
  assert.match(note.textContent, /Method changed/);
  assert.equal(note.textContent.includes('lowest and highest'), a === '1' || b === '1');
  model._reanalyzed = null;
  note.querySelector('button').click();
  assert.strictEqual(model._reanalyzed, target);
  Compare.clear();
}

assert.strictEqual(sawError, false, 'no console/jsdom error across the whole run');
process.stdout.write('OK\n');
