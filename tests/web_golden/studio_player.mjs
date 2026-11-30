// jsdom harness for Studio's Player (web/app/components/player.ts) and the Timeline section's
// header, zoom and readout (web/app/studio/timeline-section.ts) over a timeline stub. Each case runs in a fresh window and reports what it
// observed; tests/test_web/test_studio_player_dom.py asserts on the printed JSON.

import { dirname, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

import { JSDOM } from 'jsdom';
import installDialogStub from './dialog-stub.cjs';

import { bundleModule } from './module-entry.mjs';

const HERE = dirname(fileURLToPath(import.meta.url));
const STATIC_DIR = resolve(HERE, '..', '..', 'src/vocal_analyzer/web/static');
const bundle = (
  await bundleModule(
    {
      contents: [
        "export {player} from './web/app/components/player';",
        "export {renderTimelineSection} from './web/app/studio/timeline-section';",
        "export {prefs} from './web/app/prefs';",
      ].join('\n'),
    },
    'playerModule'
  )
).toString();

function fresh() {
  const dom = new JSDOM('<!doctype html><html><body></body></html>', {
    url: pathToFileURL(STATIC_DIR).href,
    runScripts: 'dangerously',
    pretendToBeVisual: true,
  });
  installDialogStub(dom.window);
  const script = dom.window.document.createElement('script');
  script.textContent = bundle;
  dom.window.document.body.appendChild(script);
  return { window: dom.window, doc: dom.window.document, modules: dom.window.playerModule };
}

function mountPlayer(modules, doc, calls) {
  const ui = modules.player({
    clock: (s) => Math.floor(s / 60) + ':' + String(Math.round(s) % 60).padStart(2, '0'),
    keyTime: (key, shift, current) => (key === 'ArrowRight' ? current + (shift ? 5 : 1) : null),
    onToggle: () => calls.push('toggle'),
    onSpeed: () => calls.push('speed'),
    onSeek: (s) => calls.push('seek ' + s),
    ids: true,
  });
  doc.body.appendChild(ui.root);
  return ui;
}

function playerState(root) {
  const q = (selector) => root.querySelector(selector);
  return {
    playLabel: q('#play-btn').getAttribute('aria-label'),
    playDisabled: q('#play-btn').disabled,
    speedDisabled: q('#speed-btn').disabled,
    now: q('.va-player__now').textContent,
    total: q('.va-player__total').textContent,
    fill: q('.va-player__fill').style.width,
    valueText: q('#scrub').getAttribute('aria-valuetext'),
    scrubDisabled: q('#scrub').getAttribute('aria-disabled'),
  };
}

// The timeline section as index.html lays it out, around a renderer stub that records the calls
// and lets a case feed it a view state or a hover.
function mountSection(doc) {
  const section = doc.createElement('section');
  section.className = 'va-timeline';
  const head = doc.createElement('div');
  head.id = 'timeline-head';
  const plot = doc.createElement('div');
  plot.className = 'va-timeline__plot';
  plot.appendChild(doc.createElement('canvas'));
  section.append(head, plot);
  doc.body.appendChild(section);
  const calls = [];
  const timeline = {
    view: null,
    hover: null,
    setZoomMode(mode) {
      calls.push('zoom ' + mode);
    },
    zoomBy(direction) {
      calls.push('zoomBy ' + direction);
    },
    onView(fn) {
      this.view = fn;
    },
    onHover(fn) {
      this.hover = fn;
    },
  };
  return { section, timeline, calls };
}

const cases = {
  noAudio() {
    const { doc, modules } = fresh();
    const calls = [];
    const ui = mountPlayer(modules, doc, calls);
    ui.setTime(0, 24);
    doc.getElementById('play-btn').click();
    doc
      .getElementById('scrub')
      .dispatchEvent(
        new doc.defaultView.KeyboardEvent('keydown', { key: 'ArrowRight', bubbles: true })
      );
    return { ...playerState(ui.root), calls };
  },
  playing() {
    const { doc, modules } = fresh();
    const calls = [];
    const ui = mountPlayer(modules, doc, calls);
    ui.setAudio(true);
    ui.setTime(8.4, 24);
    doc.getElementById('play-btn').click();
    ui.setPlaying(true);
    ui.setSpeed(1.5);
    doc.getElementById('speed-btn').click();
    doc.getElementById('scrub').dispatchEvent(
      new doc.defaultView.KeyboardEvent('keydown', {
        key: 'ArrowRight',
        shiftKey: true,
        bubbles: true,
      })
    );
    return {
      ...playerState(ui.root),
      calls,
      speed: doc.getElementById('speed-btn').textContent,
      buttons: [...ui.root.querySelectorAll('button')].map(
        (b) => b.getAttribute('aria-label') || b.textContent
      ),
    };
  },
  waveformScrub() {
    // The scrub drawn from the timeline's peak envelope: 320 samples, loudest 0.5 in the middle,
    // reach 160 bars; at 6 s of 24 s the first quarter of the bars is played.
    const { doc, modules } = fresh();
    const ui = mountPlayer(modules, doc, []);
    ui.setAudio(true);
    const peaks = Array.from({ length: 320 }, (_, i) => (i === 160 ? -0.5 : 0.25));
    ui.setWaveform(peaks);
    ui.setTime(6, 24);
    const bars = [...ui.root.querySelectorAll('.va-player__scrub .va-waveform__bar')];
    const drawn = {
      bars: bars.length,
      played: bars.filter((b) => b.hasAttribute('data-played')).length,
      tallest: Math.max(...bars.map((b) => Number(b.getAttribute('height')))),
      quiet: Number(bars[0].getAttribute('height')),
      wave: doc.getElementById('scrub').hasAttribute('data-wave'),
    };
    ui.setWaveform(null);
    return {
      ...drawn,
      afterClear: {
        bars: ui.root.querySelectorAll('.va-waveform__bar').length,
        wave: doc.getElementById('scrub').hasAttribute('data-wave'),
      },
    };
  },
  ofLabel() {
    // "of" joins the times on a phone's play bar ("3:50 of 5:40"); it is hidden without audio.
    const { doc, modules } = fresh();
    const ui = mountPlayer(modules, doc, []);
    const of = () => ui.root.querySelector('.va-player__of');
    const before = of().hidden;
    ui.setAudio(true);
    return {
      before,
      withAudio: of().hidden,
      text: of().textContent,
      order: [...ui.root.children].map((n) => n.className.replace('va-player__', '')),
    };
  },
  transportOnly() {
    // Compare's transport: no page ids that would clash with the reading's player.
    const { doc, modules } = fresh();
    const calls = [];
    const ui = modules.player({
      clock: (s) => Math.floor(s / 60) + ':' + String(Math.round(s) % 60).padStart(2, '0'),
      keyTime: () => null,
      onToggle: () => calls.push('toggle'),
      onSpeed: () => calls.push('speed'),
      onSeek: (s) => calls.push('seek ' + s),
    });
    doc.body.appendChild(ui.root);
    ui.setAudio(true);
    ui.root.querySelector(".va-player__play, [aria-label='Play']").click();
    return {
      calls,
      ids: [...ui.root.querySelectorAll('[id]')].map((n) => n.id),
      buttons: [...ui.root.querySelectorAll('button')].map(
        (b) => b.getAttribute('aria-label') || b.textContent
      ),
    };
  },
  loop() {
    // The reading's transport with Loop phrase: usable with audio and rows, pressed while on.
    const { doc, modules } = fresh();
    const calls = [];
    const ui = modules.player({
      clock: (s) => Math.floor(s / 60) + ':' + String(Math.round(s) % 60).padStart(2, '0'),
      keyTime: () => null,
      onToggle: () => calls.push('toggle'),
      onSpeed: () => calls.push('speed'),
      onSeek: (s) => calls.push('seek ' + s),
      onLoop: () => calls.push('loop'),
      ids: true,
    });
    doc.body.appendChild(ui.root);
    const button = ui.root.querySelector('#loop-btn');
    const state = () => ({
      disabled: button.disabled,
      pressed: button.getAttribute('aria-pressed'),
    });
    ui.setLoop(false, true);
    button.click();
    const noAudio = { ...state(), calls: [...calls] };
    ui.setAudio(true);
    ui.setLoop(false, false);
    button.click();
    const noRows = { ...state(), calls: [...calls] };
    ui.setLoop(false, true);
    button.click();
    ui.setLoop(true, true);
    return {
      noAudio,
      noRows,
      on: { ...state(), calls },
      label: button.getAttribute('aria-label'),
      buttons: [...ui.root.querySelectorAll('button')].map(
        (b) => b.getAttribute('aria-label') || b.textContent
      ),
    };
  },
  zoomFromSetting() {
    const { doc, modules } = fresh();
    modules.prefs.get = () => ({ display: { default_timeline_zoom: 'full' } });
    const { section, timeline, calls } = mountSection(doc);
    modules.renderTimelineSection(section, timeline);
    const pressed = () =>
      [...section.querySelectorAll('.va-seg__btn')]
        .filter((b) => b.getAttribute('aria-pressed') === 'true')
        .map((b) => b.textContent);
    const opened = pressed();
    timeline.view({
      zoom: 'phrase',
      view: { start: 224, end: 236 },
      caption: 'Phrase 35, 3:47 to 3:52',
    });
    const afterView = pressed();
    // The renderer's view already pressed Phrase, so pressing it again does nothing; Full asks.
    [...section.querySelectorAll('.va-seg__btn')].find((b) => b.textContent === 'Phrase').click();
    [...section.querySelectorAll('.va-seg__btn')].find((b) => b.textContent === 'Full').click();
    section.querySelector("[aria-label='Zoom in']").click();
    section.querySelector("[aria-label='Zoom out']").click();
    timeline.hover({
      x: 100,
      time: 227.44,
      readout: {
        time: '3:47.4',
        word: 'Why',
        pitch: { text: '172 Hz', status: 'inside your band', state: 'in' },
        resonance: '1319 Hz',
      },
    });
    const readout = section.querySelector('.va-timeline__readout');
    const shown = {
      hidden: readout.hidden,
      text: [...readout.querySelectorAll('.va-timeline__readout-line')].map((l) => l.textContent),
      state: readout.querySelector('[data-state]').getAttribute('data-state'),
      left: readout.style.left,
    };
    timeline.hover(null);
    return {
      calls,
      opened,
      afterView,
      afterPress: pressed(),
      title: section.querySelector('h2').textContent,
      caption: section.querySelector('.va-timeline__caption').textContent,
      captionInTitleRow: !!section.querySelector('.va-section-header__title .va-timeline__caption'),
      controls: [...section.querySelectorAll('.va-section-header__controls button')].map(
        (b) => b.getAttribute('aria-label') || b.textContent
      ),
      shown,
      hiddenAfterLeave: readout.hidden,
    };
  },
  explainSheet() {
    const { doc, modules } = fresh();
    modules.prefs.get = () => null;
    const { section, timeline } = mountSection(doc);
    modules.renderTimelineSection(section, timeline);
    section.querySelector("[aria-label='Explain the timeline']").click();
    const sheet = doc.querySelector('.va-explain-sheet');
    return {
      sections: [...sheet.querySelectorAll('.va-explain-sheet__section')].map((s) => s.textContent),
    };
  },
  zoomWithoutSetting() {
    const { doc, modules } = fresh();
    modules.prefs.get = () => null;
    const { section, timeline, calls } = mountSection(doc);
    modules.renderTimelineSection(section, timeline);
    return { calls };
  },
};

const out = {};
for (const [name, run] of Object.entries(cases)) out[name] = run();
process.stdout.write(JSON.stringify(out));
