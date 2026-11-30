// jsdom harness for the reading's transcript rows (web/app/studio/transcript-rows.ts). Each case
// renders a report into a fresh window and reports the rows in order, what playback marks, what
// pressing seeks to and how following scrolls; tests/test_web/test_studio_transcript_dom.py asserts
// on the printed JSON. jsdom lays nothing out, so the following cases give the list, the words and
// the page the sizes and positions the browser would.

import { dirname, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

import { JSDOM } from 'jsdom';

import { bundleModule } from './module-entry.mjs';

const HERE = dirname(fileURLToPath(import.meta.url));
const STATIC_DIR = resolve(HERE, '..', '..', 'src/vocal_analyzer/web/static');
const bundle = (
  await bundleModule(
    { contents: "export {TranscriptRows} from './web/app/studio/transcript-rows';" },
    'transcriptModule'
  )
).toString();

function mount() {
  const dom = new JSDOM(
    '<!doctype html><html><body><section id="card" hidden></section></body></html>',
    { url: pathToFileURL(STATIC_DIR).href, runScripts: 'dangerously', pretendToBeVisual: true }
  );
  const script = dom.window.document.createElement('script');
  script.textContent = bundle;
  dom.window.document.body.appendChild(script);
  const card = dom.window.document.getElementById('card');
  return { window: dom.window, card, view: new dom.window.transcriptModule.TranscriptRows(card) };
}

// The list as a window 300 px tall over 1000 px of rows, recording each scroll it is asked for.
function scrollingList(card) {
  const list = card.querySelector('.va-transcript__rows');
  const scrolls = [];
  Object.defineProperty(list, 'scrollHeight', { value: 1000 });
  Object.defineProperty(list, 'clientHeight', { value: 300 });
  list.scrollTo = (options) => scrolls.push(options);
  return { list, scrolls };
}

const wordNode = (card, text) =>
  [...card.querySelectorAll('.va-trow__word')].find((w) => w.textContent === text);
// A word `top` px down the list's content, laid out as the browser does: its offsetTop counts from
// its row, which is positioned, and its box from the list's top (0 in jsdom, never scrolled).
const placeLine = (node, top) => {
  Object.defineProperty(node, 'offsetTop', { value: 12, configurable: true });
  node.getBoundingClientRect = () => ({
    top,
    bottom: top + 24,
    left: 0,
    right: 40,
    width: 40,
    height: 24,
  });
};
const pillOf = (card) => {
  const pill = card.querySelector('.va-transcript__follow');
  return { hidden: pill.hidden, text: pill.textContent, label: pill.getAttribute('aria-label') };
};

function rowsOf(card) {
  return [...card.querySelectorAll('.va-trow')].map((row) => ({
    kind: row.dataset.kind,
    time: row.querySelector('.va-trow__time').textContent,
    share: row.querySelector('.va-trow__pct')?.textContent ?? null,
    fill: row.querySelector('.va-trow__fill')?.style.width ?? null,
    words: [...row.querySelectorAll('.va-trow__word')].map(
      (w) => w.textContent + (w.classList.contains('is-outside') ? '*' : '')
    ),
    text: row.querySelector('.va-trow__words').textContent,
  }));
}

function describe(card) {
  return {
    hidden: card.hidden,
    caption: card.querySelector('.va-caption')?.textContent ?? null,
    collapsed: card.querySelector('.va-transcript__rows')?.dataset.collapsed !== undefined,
    showAll: card.querySelector('.va-transcript__all')?.textContent ?? null,
    rows: rowsOf(card),
  };
}

const take = { full_text: '', model_name: 'small', vowel_formants: [] };
const band = { pitch: { low: 165, high: 255 } };
// Two phrases 1.5 s apart, with a word that sat under the band, and a wordless stretch between.
const REPORT = {
  transcript: {
    ...take,
    segments: [
      { text: 'Hello', start: 1.0, end: 1.4 },
      { text: 'there,', start: 1.5, end: 1.9 },
      { text: 'Moon.', start: 124.92, end: 126.32 },
    ],
    non_speech_spans: [{ start: 30.42, end: 47.98 }],
  },
  timeline: {
    pitch_contour: [
      [1.0, 200],
      [1.2, 200],
      [1.5, 150],
      [1.7, 140],
      [1.9, null],
      [125, 200],
      [126, 210],
    ],
  },
  targets: band,
};

const cases = {
  rowsAndCaption() {
    const { card, view } = mount();
    view.setData(REPORT);
    return describe(card);
  },
  playback() {
    const { card, view } = mount();
    view.setData(REPORT);
    const marks = () => ({
      playing: [...card.querySelectorAll('.va-trow.is-playing .va-trow__time')].map(
        (t) => t.textContent
      ),
      current: [...card.querySelectorAll('.va-trow__word.is-current')].map((w) => w.textContent),
    });
    view.update(1.6);
    const during = marks();
    // Between "Hello" (to 1.4 s) and "there," (from 1.5 s) the mark stays on "Hello".
    view.update(1.45);
    const between = marks();
    view.update(40);
    const silent = marks();
    view.update(200);
    const after = marks();
    return { during, between, silent, after };
  },
  seeks() {
    const { card, view } = mount();
    view.setData(REPORT);
    const seeks = [];
    view.onSeek((time, play) => seeks.push([time, play]));
    card.querySelectorAll('.va-trow__time')[1].click();
    [...card.querySelectorAll('.va-trow__word')].find((w) => w.textContent === 'Moon.').click();
    card.querySelector('.va-trow__words--none').click();
    return { seeks, label: card.querySelectorAll('.va-trow__time')[1].getAttribute('aria-label') };
  },
  steps() {
    const { window, card, view } = mount();
    view.setData(REPORT);
    const seeks = [];
    view.onSeek((time, play) => seeks.push([time, play]));
    const times = [...card.querySelectorAll('.va-trow__time')];
    const press = (node, key) =>
      node.dispatchEvent(
        new window.KeyboardEvent('keydown', { key, bubbles: true, cancelable: true })
      );
    const focused = () => window.document.activeElement.textContent;
    times[0].focus();
    press(times[0], 'ArrowDown');
    const afterDown = { seeks: [...seeks], focused: focused() };
    press(window.document.activeElement, 'ArrowUp');
    const afterUp = { seeks: [...seeks], focused: focused() };
    press(times[2], 'ArrowDown');
    const pastLast = seeks.length;
    const box = window.document.createElement('textarea');
    card.querySelector('.va-trow').appendChild(box);
    press(box, 'ArrowDown');
    return { afterDown, afterUp, pastLast, inText: seeks.length };
  },
  following() {
    const { window, card, view } = mount();
    view.setData(REPORT);
    const { list, scrolls } = scrollingList(card);
    placeLine(wordNode(card, 'Hello'), 600);
    placeLine(wordNode(card, 'there,'), 600);
    view.setPlaying(true);
    view.update(1.2);
    view.update(1.6);
    const onOneLine = scrolls.length;
    list.dispatchEvent(new window.Event('wheel', { bubbles: true }));
    placeLine(wordNode(card, 'there,'), 640);
    view.update(1.7);
    const detached = { scrolls: scrolls.length, pill: pillOf(card) };
    view.setPlaying(false);
    const paused = pillOf(card).hidden;
    view.setPlaying(true);
    card.querySelector('.va-transcript__follow').click();
    const pressed = { scrolls: scrolls.slice(1), pill: pillOf(card).hidden };
    card
      .querySelector('.va-trow__time')
      .dispatchEvent(new window.KeyboardEvent('keydown', { key: 'PageDown', bubbles: true }));
    view.update(1.75);
    const byKey = scrolls.length;
    view.update(1.0, true);
    const sought = scrolls.slice(byKey);
    return {
      first: scrolls[0],
      onOneLine,
      detached,
      paused,
      pressed,
      byKey,
      sought,
      pillAfterSeek: pillOf(card).hidden,
    };
  },
  pressHolds() {
    const { card, view } = mount();
    view.setData(REPORT);
    const { scrolls } = scrollingList(card);
    // As playback.ts does, a seek marks the time at once and follows again.
    view.onSeek((time) => view.update(time, true));
    placeLine(wordNode(card, 'Hello'), 600);
    placeLine(wordNode(card, 'there,'), 640);
    view.setPlaying(true);
    wordNode(card, 'Hello').click();
    view.update(1.2);
    const pressed = scrolls.length;
    view.update(1.6);
    return { pressed, next: scrolls };
  },
  caret() {
    const { window, card, view } = mount();
    view.setData(REPORT);
    const { scrolls } = scrollingList(card);
    const box = window.document.createElement('textarea');
    card.querySelector('.va-trow').appendChild(box);
    box.focus();
    placeLine(wordNode(card, 'Hello'), 600);
    view.update(1.2);
    const typing = scrolls.length;
    box.blur();
    view.update(1.25);
    return { typing, after: scrolls };
  },
  reducedMotion() {
    const { window, card, view } = mount();
    window.matchMedia = (query) => ({ matches: query === '(prefers-reduced-motion: reduce)' });
    view.setData(REPORT);
    const { scrolls } = scrollingList(card);
    placeLine(wordNode(card, 'Hello'), 600);
    view.update(1.2);
    return scrolls;
  },
  phonePage() {
    const { window, card, view } = mount();
    view.setData(REPORT);
    const scrolls = [];
    window.scrollBy = (options) => scrolls.push(options);
    let docked = true;
    view.setFollowBand(() => (docked ? { top: 56, bottom: 500 } : null));
    wordNode(card, 'Hello').getBoundingClientRect = () => ({
      top: 700,
      bottom: 724,
      left: 0,
      right: 40,
      width: 40,
      height: 24,
    });
    wordNode(card, 'there,').getBoundingClientRect = () => ({
      top: 650,
      bottom: 674,
      left: 0,
      right: 40,
      width: 40,
      height: 24,
    });
    view.update(1.2);
    const followed = [...scrolls];
    window.document.dispatchEvent(new window.Event('touchmove', { bubbles: true }));
    view.update(1.6);
    const afterTouch = scrolls.length;
    docked = false;
    view.update(1.2, true);
    return { followed, afterTouch, undocked: scrolls.length };
  },
  withoutBand() {
    const { card, view } = mount();
    view.setData({ ...REPORT, targets: {} });
    return describe(card);
  },
  // Every word with voiced frames under or over the band: 140 to 150 Hz, then 300 Hz.
  mostlyOutside() {
    const { card, view } = mount();
    view.setData({
      ...REPORT,
      timeline: {
        pitch_contour: [
          [1.0, 150],
          [1.2, 150],
          [1.5, 150],
          [1.7, 140],
          [125, 300],
          [126, 300],
        ],
      },
    });
    return describe(card);
  },
  manyRows() {
    const { card, view } = mount();
    const segments = Array.from({ length: 9 }, (_, i) => ({
      text: 'w' + i,
      start: i * 3,
      end: i * 3 + 1,
    }));
    view.setData({
      transcript: { ...take, segments },
      timeline: { pitch_contour: [] },
      targets: band,
    });
    const before = describe(card);
    view.update(24.5);
    const afterPlayback = describe(card);
    return {
      before: { collapsed: before.collapsed, showAll: before.showAll, rows: before.rows.length },
      afterPlayback: { collapsed: afterPlayback.collapsed, showAll: afterPlayback.showAll },
    };
  },
  // Three wordless stretches, then six phrases: on a phone 1.5 + 4 rows show at first.
  halfRows() {
    const { card, view } = mount();
    const non_speech_spans = [0, 1, 2].map((i) => ({ start: i * 3, end: i * 3 + 2 }));
    const segments = Array.from({ length: 6 }, (_, i) => ({
      text: 'w' + i,
      start: 9 + i * 3,
      end: 9 + i * 3 + 1,
    }));
    view.setData({
      transcript: { ...take, segments, non_speech_spans },
      timeline: { pitch_contour: [] },
      targets: band,
    });
    const rows = [...card.querySelectorAll('.va-trow')];
    const before = {
      collapsed: describe(card).collapsed,
      showAll: describe(card).showAll,
      shown: rows
        .filter((row) => !row.hasAttribute('data-beyond'))
        .map((row) => row.querySelector('.va-trow__words').textContent),
    };
    // Playback reaching the fifth phrase, the first row hidden, opens the list.
    view.update(13.5);
    const atFourth = describe(card).collapsed;
    view.update(21.5);
    return { before, atFourth, atFifth: describe(card).collapsed };
  },
  showAllPressed() {
    const { card, view } = mount();
    const segments = Array.from({ length: 7 }, (_, i) => ({
      text: 'w' + i,
      start: i * 3,
      end: i * 3 + 1,
    }));
    view.setData({ transcript: { ...take, segments }, timeline: {}, targets: {} });
    card.querySelector('.va-transcript__all').click();
    const after = describe(card);
    return { collapsed: after.collapsed, showAll: after.showAll };
  },
  onlyGaps() {
    const { card, view } = mount();
    view.setData({
      transcript: { ...take, segments: [], non_speech_spans: [{ start: 30.42, end: 47.98 }] },
      timeline: {},
      targets: band,
    });
    return describe(card);
  },
  emptiedAfterWords() {
    const { card, view } = mount();
    view.setData(REPORT);
    view.setData({
      transcript: { ...take, segments: [], non_speech_spans: [] },
      timeline: {},
      targets: {},
    });
    return describe(card);
  },
  noTranscript() {
    const { card, view } = mount();
    view.setData(REPORT);
    view.setData({ timeline: REPORT.timeline, targets: band });
    return describe(card);
  },
};

const out = {};
for (const [name, run] of Object.entries(cases)) out[name] = run();
process.stdout.write(JSON.stringify(out));
