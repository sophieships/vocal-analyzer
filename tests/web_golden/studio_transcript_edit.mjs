// jsdom harness for correcting the reading's words in place: the transcript rows
// (web/app/studio/transcript-rows.ts, transcript-editing.ts) driven by transcriptEdits
// (web/app/studio/transcript-edits.ts) with a fake store, re-analysis and runtime download
// question, whose answers are `runtime`, one per question. `putFails` fails every save, or each
// save in turn from a list of answers. A `coarse` mount answers
// matchMedia('(pointer: coarse)') as a touch screen does. Each case mounts a fresh window and
// reports what the rows and the fakes saw; tests/test_web/test_studio_transcript_edit_dom.py
// asserts on the printed JSON.

import { JSDOM } from 'jsdom';

import { bundleModule } from './module-entry.mjs';

const bundle = (
  await bundleModule(
    {
      contents:
        "export {TranscriptRows} from './web/app/studio/transcript-rows';" +
        "export {transcriptEdits} from './web/app/studio/transcript-edits';",
    },
    'editModule'
  )
).toString();

const take = { full_text: '', model_name: 'small', vowel_formants: [] };
// "Hi there" then a wordless stretch at 30–48 s, then "Moon."
const REPORT = {
  transcript: {
    ...take,
    segments: [
      { text: 'Hi', start: 1.0, end: 1.4 },
      { text: 'there', start: 1.5, end: 1.9 },
      { text: 'Moon.', start: 124.9, end: 126.3 },
    ],
    non_speech_spans: [{ start: 30.42, end: 47.98 }],
  },
  timeline: { pitch_contour: [] },
  targets: {},
};
const WHISPER = REPORT.transcript.segments;
// What the store answers once "Hi" became "Hello": the timing rule kept the other words.
const STORED = {
  schema: 1,
  edited_at: '2026-10-31T09:00:00+00:00',
  consumed_by: null,
  whisper_words: WHISPER,
  words: [
    { text: 'Hello', start: 1.0, end: 1.4, changed: true },
    { text: 'there', start: 1.5, end: 1.9, changed: false },
    { text: 'Moon.', start: 124.9, end: 126.3, changed: false },
  ],
};

function mount({
  edited = null,
  runtime = [],
  putFails = false,
  coarse = false,
  report = REPORT,
} = {}) {
  const dom = new JSDOM(
    '<!doctype html><html><body><section id="card" hidden></section></body></html>',
    { url: 'http://localhost/#recordings/s1', runScripts: 'dangerously', pretendToBeVisual: true }
  );
  const { window } = dom;
  window.matchMedia = (query) => ({
    matches: coarse && query === '(pointer: coarse)',
    media: query,
    addEventListener() {},
    removeEventListener() {},
  });
  const script = window.document.createElement('script');
  script.textContent = bundle;
  window.document.body.appendChild(script);
  const card = window.document.getElementById('card');
  const rows = new window.editModule.TranscriptRows(card);
  const seen = { puts: [], reanalyses: 0, problems: [], asks: 0, lanes: [], seeks: [] };
  // What the timeline's words lane is handed each time the rows render (playback.ts wires it).
  rows.onRows((shown) =>
    seen.lanes.push(shown.flatMap((row) => row.words.map((word) => word.text)).join(' '))
  );
  rows.onSeek((time, play) => seen.seeks.push([time, play]));
  const edits = window.editModule.transcriptEdits({
    rows,
    // The download question: true where the runtime is installed.
    runtimeAgreed: async () => {
      seen.asks += 1;
      return runtime.length ? runtime.shift() : true;
    },
    put: async (id, words) => {
      seen.puts.push({ id, words });
      if (Array.isArray(putFails) ? putFails.shift() : putFails)
        throw new Error('Server unavailable');
      return STORED;
    },
    reanalyze: () => {
      seen.reanalyses += 1;
    },
    problem: (title) => seen.problems.push(title),
  });
  // The open reading: aborting it closes the recording.
  const reading = new window.AbortController();
  edits.open('s1', edited, reading.signal);
  rows.setData(report);
  return { window, card, edits, seen, reading };
}

const settle = () => new Promise((done) => setTimeout(done, 0));
const wait = (ms) => new Promise((done) => setTimeout(done, ms));
const press = (window, node, key) =>
  node.dispatchEvent(new window.KeyboardEvent('keydown', { key, bubbles: true, cancelable: true }));
const input = (card) => card.querySelector('.va-trow__input');
const control = (card, label) =>
  [...card.querySelectorAll('.va-section-header__controls button')].find(
    (b) => b.textContent === label
  );
const wordNode = (card, text) =>
  [...card.querySelectorAll('.va-trow__word')].find((w) => w.textContent === text);

// A press on `node` by `pointer`; the browser's caret lands `offset` characters into the word.
async function pressAt(window, node, { pointer = 'mouse', offset = null } = {}) {
  const doc = window.document;
  doc.caretRangeFromPoint =
    offset === null
      ? undefined
      : () => {
          const range = doc.createRange();
          range.setStart(node.firstChild, offset);
          return range;
        };
  const down = new window.MouseEvent('pointerdown', { bubbles: true, cancelable: true });
  Object.defineProperty(down, 'pointerType', { value: pointer });
  node.dispatchEvent(down);
  node.dispatchEvent(new window.MouseEvent('click', { bubbles: true, cancelable: true }));
  await settle();
}

function focused(window) {
  const node = window.document.activeElement;
  if (!node || node === window.document.body) return null;
  return node.className + (node.dataset?.start ? '@' + node.dataset.start : '');
}

const _texts = (described) => described.rows.map((row) => row.text);

function describe(card) {
  return {
    caption: card.querySelector('.va-caption')?.textContent ?? null,
    controls: [...card.querySelectorAll('.va-section-header__controls button')]
      .filter((b) => !b.hidden)
      .map((b) => b.textContent),
    editing: card.hasAttribute('data-editing'),
    rows: [...card.querySelectorAll('.va-trow')].map((row) => ({
      text: row.querySelector('.va-trow__words')?.textContent ?? null,
      input: row.querySelector('.va-trow__input')?.value ?? null,
      changed: [...row.querySelectorAll('.va-trow__word.is-changed')].map(
        (word) => word.textContent
      ),
      tabindex: row.querySelector('.va-trow__words')?.getAttribute('tabindex') ?? null,
    })),
  };
}

const cases = {
  async unsureWords() {
    // Whisper was unsure of "Hi" and "there"; the stored edit changed "Hi" to "Hello".
    const segments = [
      { ...WHISPER[0], probability: 0.3 },
      { ...WHISPER[1], probability: 0.42 },
      { ...WHISPER[2], probability: 0.9 },
    ];
    const report = { ...REPORT, transcript: { ...REPORT.transcript, segments } };
    const unsure = (card) => ({
      words: [...card.querySelectorAll('.va-trow__word.is-unsure')].map((w) => w.textContent),
      caption: card.querySelector('.va-caption').textContent,
    });
    return {
      whisper: unsure(mount({ report }).card),
      edited: unsure(mount({ report, edited: { ...STORED, whisper_words: segments } }).card),
    };
  },
  async atRest() {
    const { card } = mount();
    return describe(card);
  },
  async clickPlacesCaret() {
    const { window, card, seen } = mount();
    await pressAt(window, wordNode(card, 'there'), { offset: 2 });
    return {
      seeks: seen.seeks,
      asks: seen.asks,
      caret: input(card).selectionStart,
      focused: focused(window),
      ...describe(card),
    };
  },
  async enterSavesAndMovesOn() {
    const { window, card, seen } = mount();
    await pressAt(window, wordNode(card, 'Hi'), { offset: 2 });
    input(card).value = 'Hello there';
    press(window, input(card), 'Enter');
    const moved = {
      focused: focused(window),
      caret: input(card).selectionStart,
      ...describe(card),
    };
    await settle();
    const landed = describe(card);
    press(window, input(card), 'Escape');
    await settle();
    return {
      puts: seen.puts,
      moved,
      landed,
      left: { focused: focused(window), ...describe(card) },
      lanes: [seen.lanes[0], seen.lanes.at(-1)],
    };
  },
  async noWordsRowTyped() {
    const { window, card, seen } = mount();
    await pressAt(window, card.querySelectorAll('.va-trow__words')[1]);
    const opened = input(card).value;
    input(card).value = 'la la';
    press(window, input(card), 'Enter');
    await settle();
    return { opened, words: seen.puts[0].words, next: input(card)?.value ?? null };
  },
  async escapeSaves() {
    const { window, card, seen } = mount();
    await pressAt(window, wordNode(card, 'Moon.'), { offset: 1 });
    input(card).value = 'Noon.';
    press(window, input(card), 'Escape');
    const focusAfter = focused(window);
    await settle();
    return {
      puts: seen.puts.map((put) => put.words.map((word) => word.text)),
      focused: focusAfter,
      input: input(card)?.value ?? null,
    };
  },
  async unchangedSavesNothing() {
    const { window, card, seen } = mount();
    await pressAt(window, wordNode(card, 'Hi'), { offset: 0 });
    press(window, input(card), 'Escape');
    await settle();
    return { puts: seen.puts.length, ...describe(card) };
  },
  async runtimeDeclined() {
    const { window, card, seen } = mount({ runtime: [false, true] });
    await pressAt(window, wordNode(card, 'Hi'), { offset: 1 });
    const declined = input(card)?.value ?? null;
    await pressAt(window, wordNode(card, 'Hi'), { offset: 1 });
    const opened = input(card)?.value ?? null;
    press(window, input(card), 'Escape');
    await pressAt(window, wordNode(card, 'Moon.'), { offset: 1 });
    return { declined, opened, asks: seen.asks, puts: seen.puts.length };
  },
  async failedSave() {
    const { window, card, seen } = mount({ putFails: true });
    await pressAt(window, wordNode(card, 'Hi'), { offset: 2 });
    input(card).value = 'Hello there';
    press(window, input(card), 'Escape');
    await settle();
    const after = describe(card);
    await pressAt(window, wordNode(card, 'Moon.'), { offset: 1 });
    input(card).value = 'Noon.';
    press(window, input(card), 'Escape');
    await settle();
    return {
      problems: seen.problems,
      after,
      puts: seen.puts.map((put) => put.words.map((word) => word.text)),
    };
  },
  async storedEdit() {
    const { window, card, seen } = mount({ edited: STORED });
    const before = describe(card);
    control(card, "Show Whisper's words").click();
    const whisper = describe(card);
    await pressAt(window, wordNode(card, 'Hi'), { offset: 1 });
    const clicked = { seeks: seen.seeks, input: input(card)?.value ?? null };
    control(card, 'Show your words').click();
    return { before, whisper, clicked, back: describe(card) };
  },
  async heardPopover() {
    const { window, card, seen } = mount({ edited: STORED });
    const heard = () => {
      const pop = card.querySelector('.va-heard');
      return pop
        ? {
            text: pop.querySelector('.va-heard__text').textContent,
            restore: !pop.querySelector('button').hidden,
          }
        : null;
    };
    wordNode(card, 'Hello').dispatchEvent(new window.MouseEvent('mouseover', { bubbles: true }));
    const soon = heard();
    await wait(300);
    const hovered = heard();
    wordNode(card, 'Hello').dispatchEvent(
      new window.MouseEvent('mouseout', { bubbles: true, relatedTarget: card })
    );
    await wait(250);
    const away = heard();
    wordNode(card, 'Hello').focus();
    const focusedWord = heard();
    press(window, wordNode(card, 'Hello'), 'Escape');
    const escaped = { heard: heard(), focused: focused(window) };
    wordNode(card, 'Hello').blur();
    wordNode(card, 'Hello').focus();
    card.querySelector('.va-heard button').click();
    await settle();
    return {
      soon,
      hovered,
      away,
      focusedWord,
      escaped,
      restored: seen.puts.map((put) => put.words.map((word) => word.text)),
      focused: focused(window),
    };
  },
  async joinedWords() {
    // Whisper wrote "P" then ".D.," without a leading space; the stored edit changed "My" to "Your".
    const segments = [
      { text: 'My', start: 1.0, end: 1.2 },
      { text: 'P', start: 1.3, end: 1.5 },
      { text: '.D.,', start: 1.5, end: 1.9, joins_previous: true },
      WHISPER[2],
    ];
    const report = { ...REPORT, transcript: { ...REPORT.transcript, segments } };
    const edited = {
      ...STORED,
      whisper_words: segments,
      words: [
        { text: 'Your', start: 1.0, end: 1.2, changed: true },
        { text: 'P', start: 1.3, end: 1.5, changed: false },
        { text: '.D.,', start: 1.5, end: 1.9, changed: false, joins_previous: true },
        { ...WHISPER[2], changed: false },
      ],
    };
    const whisper = mount({ report });
    const rows = _texts(describe(whisper.card));
    await pressAt(whisper.window, wordNode(whisper.card, 'P'), { offset: 0 });
    const opened = input(whisper.card).value;
    press(whisper.window, input(whisper.card), 'Escape');
    await settle();
    const yours = mount({ report, edited });
    const editedRows = _texts(describe(yours.card));
    wordNode(yours.card, 'Your').focus();
    const heard = yours.card.querySelector('.va-heard .va-heard__text')?.textContent ?? null;
    yours.card.querySelector('.va-heard button').click();
    await settle();
    return {
      rows,
      opened,
      unchangedPuts: whisper.seen.puts.length,
      editedRows,
      heard,
      restored: yours.seen.puts.map((put) => put.words.map((word) => word.text)),
    };
  },
  async rerunButton() {
    const consumed = mount({
      edited: {
        ...STORED,
        consumed_by: { job_id: 'j2', method_version: '1', at: '2026-10-31T10:00:00+00:00' },
      },
    });
    const since = mount({
      edited: {
        ...STORED,
        edited_at: '2026-10-31T11:00:00+00:00',
        consumed_by: { job_id: 'j2', method_version: '1', at: '2026-10-31T10:00:00+00:00' },
      },
    });
    control(since.card, 'Re-analyze with your words').click();
    return {
      consumed: describe(consumed.card).controls,
      since: describe(since.card).controls,
      reanalyses: since.seen.reanalyses,
    };
  },
  async settleForReanalysis() {
    const { window, card, seen, edits } = mount();
    await pressAt(window, wordNode(card, 'Hi'), { offset: 2 });
    input(card).value = 'Hello there';
    const source = await edits.settle();
    return { source, puts: seen.puts.length, ...describe(card) };
  },
  async settleFailed() {
    const { window, card, edits } = mount({ putFails: true });
    await pressAt(window, wordNode(card, 'Hi'), { offset: 2 });
    input(card).value = 'Hello there';
    return { source: await edits.settle(), ...describe(card) };
  },
  async failedSaveThenReanalyze() {
    // A row's save fails; Re-analyze then settles the words as the reading does before it re-analyzes.
    const run = async (putFails) => {
      const { window, card, seen, edits } = mount({ putFails });
      await pressAt(window, wordNode(card, 'Hi'), { offset: 2 });
      input(card).value = 'Hello there';
      press(window, input(card), 'Escape');
      await settle();
      if (await edits.settle()) seen.reanalyses += 1;
      return {
        puts: seen.puts.map((put) => put.words.map((word) => word.text)),
        reanalyses: seen.reanalyses,
        problems: seen.problems,
        tabindex: describe(card).rows.map((row) => row.tabindex),
      };
    };
    return { lands: await run([true, false]), failsAgain: await run([true, true]) };
  },
  async rerunNotRun() {
    // The words settle for a re-analysis that starts and then fails.
    const { window, card, edits } = mount({ edited: STORED });
    const source = await edits.settle();
    const settled = describe(card).rows.map((row) => row.tabindex);
    edits.started();
    edits.ended(false);
    const after = describe(card);
    await pressAt(window, wordNode(card, 'Moon.'), { offset: 1 });
    return {
      source,
      settled,
      tabindex: after.rows.map((row) => row.tabindex),
      controls: after.controls,
      opened: input(card)?.value ?? null,
    };
  },
  async unchangedEdit() {
    const { card, edits } = mount({
      edited: {
        ...STORED,
        words: STORED.words.map((w, i) => ({ ...w, text: WHISPER[i].text, changed: false })),
      },
    });
    return { controls: describe(card).controls, source: await edits.settle() };
  },
  async deletedWord() {
    // "there" deleted: no word is changed, and the row ends at "Hi".
    const { card } = mount({
      edited: {
        ...STORED,
        words: [{ ...STORED.words[0], text: 'Hi', changed: false }, STORED.words[2]],
      },
    });
    const before = describe(card);
    control(card, "Show Whisper's words").click();
    return { before, whisper: describe(card) };
  },
  async leavingSaves() {
    const { window, card, seen, reading } = mount();
    await pressAt(window, wordNode(card, 'Hi'), { offset: 2 });
    input(card).value = 'Hello there';
    reading.abort();
    await settle();
    return {
      puts: seen.puts.map((put) => put.words.map((word) => word.text)),
      reanalyses: seen.reanalyses,
    };
  },
  async touch() {
    const { window, card, seen } = mount({ coarse: true });
    const before = describe(card);
    await pressAt(window, wordNode(card, 'Hi'), { pointer: 'touch', offset: 1 });
    const tapped = { seeks: [...seen.seeks], input: input(card)?.value ?? null };
    control(card, 'Edit').click();
    await settle();
    const editing = describe(card);
    await pressAt(window, wordNode(card, 'there'), { pointer: 'touch', offset: 1 });
    const opened = {
      input: input(card)?.value ?? null,
      caret: input(card)?.selectionStart ?? null,
      seeks: seen.seeks.length,
    };
    input(card).value = 'Hi where';
    control(card, 'Done').click();
    await settle();
    const done = describe(card);
    await pressAt(window, wordNode(card, 'Hello'), { pointer: 'touch', offset: 1 });
    const heard = card.querySelector('.va-heard .va-heard__text')?.textContent ?? null;
    return {
      before,
      tapped,
      editing,
      opened,
      puts: seen.puts.map((put) => put.words.map((word) => word.text)),
      done,
      heard,
      seeks: seen.seeks,
    };
  },
};

const out = {};
for (const [name, run] of Object.entries(cases)) out[name] = await run();
process.stdout.write(JSON.stringify(out));
