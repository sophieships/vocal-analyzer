import type { AnalysisReport, Contracts } from '../application/contracts';
import type { TypedWord } from '../application/operations';
import { button, iconButton } from '../components/button';
import { chip } from '../components/chip';
import { sectionHeader } from '../components/section-header';
import { clock } from '../recordings-format';
import { el } from '../shared/dom-helpers';
import * as E from './transcript-edit-logic';
import { TranscriptFollow, typing, type FollowBand } from './transcript-follow';
import { spokenWord } from './transcript-follow-logic';
import { rowEditor, type RowEditor } from './transcript-row-editor';
import * as T from './transcript-rows-logic';

/*
 * The reading's "Transcript" section (STUDIO.md, Reading item 4; RECORDINGS-COMPONENTS.md,
 * Transcript row): the header with its count caption, then one row per phrase: its time range,
 * its share inside the pitch band over a small bar, and its words, the ones that sat mostly
 * outside the band in bold. A wordless voiced stretch is a "No words" row. During playback the
 * row and the word being spoken are marked and followed (transcript-follow.ts); the time plays the
 * phrase, a word seeks to itself, and with focus in the list ↑ and ↓ move to the phrase before or
 * after. On a phone the rows flow in the page, the first PHONE_ROWS at first, with "Show all N
 * rows"; from 640 px the list scrolls on its own.
 *
 * Editing the words (TRANSCRIPT-EDITING.md): with edit hooks every row has the pencil
 * "Edit words", which opens that row's words in a box; one row edits at a time. The rows read
 * the person's edited words once there are any, and a row holding a word Whisper did not write
 * there has the "Edited" chip and "Show original", which swaps the row to Whisper's words.
 */

/** Rows a phone shows before "Show all N rows". */
export const PHONE_ROWS = 6;

const EDITING_CAPTION = 'Editing. Change any word; it keeps its place in the recording.';

type EditedTranscript = Contracts['EditedTranscript'];

/** What editing asks of the reading (transcript-edits.ts). */
export interface EditHooks {
  /** Before a row opens: resolves true once it may (the prompt, the first time), false to leave it closed. */
  begin(opener: HTMLElement): Promise<boolean>;
  /** Stores the whole transcript; the stored edit, or null when storing failed and was reported. */
  commit(words: TypedWord[]): Promise<EditedTranscript | null>;
}

interface RowView { row: T.TranscriptRow; node: HTMLElement; words: HTMLElement[] }

type Report = Pick<AnalysisReport, 'transcript' | 'timeline' | 'targets'>;

export class TranscriptRows {
  _host: HTMLElement;
  _list: HTMLElement | null = null;
  _caption: HTMLElement | null = null;
  _rows: RowView[] = [];
  _playing: RowView | null = null;
  _current: HTMLElement | null = null;
  // A press on a row's time (play: true) or a word, and ↑ or ↓.
  _seek: ((time: number, play: boolean) => void) | null = null;
  _follow: TranscriptFollow;
  _onRows: ((rows: T.TranscriptRow[]) => void) | null = null;
  _result: Report | null = null;
  _edited: EditedTranscript | null = null;
  _hooks: EditHooks | null = null;
  // Rows showing Whisper's words, by their start.
  _original = new Set<number>();
  // Each row's reach for Whisper's words (transcript-edit-logic.ts, rowReaches).
  _reach = new Map<T.TranscriptRow, { start: number; end: number }>();
  _editing: { view: RowView; editor: RowEditor } | null = null;
  // A pencil's prompt or a commit is under way; other pencils wait.
  _busy = false;
  _expanded = false;
  _time = -1;

  constructor(host: HTMLElement) {
    this._host = host;
    this._follow = new TranscriptFollow(host);
    host.addEventListener('click', event => {
      const target = event.target as Element;
      const word = target.closest<HTMLElement>('.va-trow__word');
      const time = target.closest<HTMLElement>('.va-trow__time');
      const start = parseFloat((word ?? time)?.dataset.start ?? '');
      if (!isNaN(start)) this._seek?.(start, !word);
    });
    host.addEventListener('keydown', event => this._step(event));
  }

  /** Whether the recording is playing: "Follow playback" shows only then. */
  setPlaying(on: boolean) { this._follow.setPlaying(on); }

  /** On a phone, the band of the screen the page keeps the playing line in, or null while the page does not follow (reading-unit.ts). */
  setFollowBand(band: () => FollowBand | null) { this._follow.setBand(band); }

  /** Hears the rows each time they render: the report's words, or the person's stored words in their place. */
  onRows(fn: (rows: T.TranscriptRow[]) => void) { this._onRows = fn; }

  /** The person's edited transcript the rows read, and the hooks that make them editable (null: read only). Takes effect at the next setData. */
  setEdit(edited: EditedTranscript | null, hooks: EditHooks | null) {
    this._edited = edited;
    this._hooks = hooks;
  }

  /** Renders a report's rows, or clears the section when it has no words and no wordless stretch. */
  setData(result: Report | null | undefined) {
    this._result = result ?? null;
    this._time = -1;
    this._follow.reset();
    this._original.clear();
    this._editing = null;
    this._expanded = false;
    this._list = null;
    this._render();
  }

  _render() {
    const result = this._result;
    const rows = result ? T.transcriptRows(result, this._edited?.words ?? T.reportWords(result)) : [];
    this._onRows?.(rows);
    if (!result || !rows.length) { this.clear(); return; }
    this._playing = null;
    this._current = null;
    const reaches = E.rowReaches(rows);
    this._reach = new Map(rows.map((row, i) => [row, reaches[i]]));
    this._rows = rows.map(row => this._rowView(row));
    const collapsed = rows.length > PHONE_ROWS && !this._expanded;
    const previous = this._list;
    const list = el('ol', { class: 'va-transcript__rows', attrs: { 'aria-label': 'Phrases' }, children: this._rows.map(view => view.node) });
    if (collapsed) list.dataset.collapsed = '';
    this._list = list;
    const showAll = collapsed ? button({ label: 'Show all ' + rows.length + ' rows', kind: 'secondary', onPress: () => this._expand() }) : null;
    showAll?.classList.add('va-transcript__all');
    const header = sectionHeader({ title: 'Transcript', id: 'transcript-title', caption: T.transcriptCaption(rows, rows.filter(row => this._was(row) !== null).length) });
    this._caption = header.querySelector('.va-caption');
    this._host.replaceChildren(header, list, this._follow.pill, ...(showAll ? [showAll] : []));
    this._follow.setList(list);
    if (previous) list.scrollTop = previous.scrollTop;
    this._host.hidden = false;
    if (this._time >= 0) this._mark(this._time, false);
  }

  _rowView(row: T.TranscriptRow): RowView {
    const range = clock(row.start) + '–' + clock(row.end);
    const time = el('button', { class: 'va-trow__time', text: range,
      attrs: { type: 'button', 'data-start': row.start, 'aria-label': 'Play from ' + clock(row.start) } });
    const pct = row.inBand === null ? null : Math.round(row.inBand * 100);
    const fill = el('span', { class: 'va-trow__fill' });
    if (pct !== null) fill.style.width = pct + '%';
    const share = el('span', { class: 'va-trow__share', children: pct === null ? [] : [
      el('span', { class: 'va-trow__pct', text: pct + ' % inside' }),
      el('span', { class: 'va-trow__bar', attrs: { 'aria-hidden': 'true' }, children: [fill] }),
    ] });
    const edited = this._was(row) !== null;
    const original = edited && this._original.has(row.start);
    const shown = original && this._result ? T.rowWords(this._result, E.originalWords(this._edited!.whisper_words, this._reach.get(row)!)) : row.words;
    const words = shown.map(word => el('span', {
      class: 'va-trow__word' + (word.outside ? ' is-outside' : ''), text: word.text, attrs: { 'data-start': word.start },
    }));
    const text = row.kind === 'no-words' || !shown.length
      ? el('p', { class: 'va-trow__words va-trow__words--none', text: 'No words' })
      : el('p', { class: 'va-trow__words', children: words.flatMap((node, i) => (i ? [document.createTextNode(' '), node] : [node])) });
    const node = el('li', { class: 'va-trow', attrs: { 'data-kind': row.kind }, children: [time, share, text, this._aside(row, edited, original)] });
    // Whisper's words are not the row's: playback marks the row alone.
    return { row, node, words: original ? [] : words };
  }

  // Whisper's words in the row's reach as one line, when the row's words differ from them.
  _was(row: T.TranscriptRow): string | null {
    const reach = this._reach.get(row);
    if (!this._edited || !reach) return null;
    const was = E.typedWords(E.lineOf(E.originalWords(this._edited.whisper_words, reach))).join(' ');
    return T.rowEdited(row) || was !== E.lineOf(row.words) ? was : null;
  }

  // The chip, Show original and the pencil, after the words.
  _aside(row: T.TranscriptRow, edited: boolean, original: boolean) {
    const swap = edited ? button({ label: original ? 'Show your words' : 'Show original', kind: 'quiet', dense: true, onPress: () => {
      if (original) this._original.delete(row.start);
      else this._original.add(row.start);
      this._redraw(row);
    } }) : null;
    swap?.classList.add('va-trow__swap');
    const pencil = this._hooks ? iconButton('pencil', 'Edit words, ' + clock(row.start) + '–' + clock(row.end)) as HTMLButtonElement : null;
    pencil?.classList.add('va-trow__edit');
    pencil?.addEventListener('click', () => void this._edit(row, pencil));
    return edited || pencil ? el('div', { class: 'va-trow__aside', children: [edited ? chip({ text: 'Edited' }) : null, swap, pencil] }) : null;
  }

  // Draws one row again in place, leaving an open row as it is.
  _redraw(row: T.TranscriptRow) {
    const index = this._rows.findIndex(view => view.row === row);
    if (index < 0) return;
    const view = this._rowView(row);
    this._rows[index].node.replaceWith(view.node);
    if (this._playing === this._rows[index]) { this._playing = null; this._current = null; }
    this._rows[index] = view;
    if (this._time >= 0) this._mark(this._time, false);
  }

  async _edit(target: T.TranscriptRow, pencil: HTMLElement) {
    const hooks = this._hooks;
    if (!hooks || this._busy) return;
    this._busy = true;
    let may = false;
    try {
      // One row edits at a time: the open row is stored first, which may regroup the rows.
      if (this._editing && !await this._commit()) return;
      may = await hooks.begin(pencil);
    } finally {
      this._busy = false;
    }
    if (!may || this._hooks !== hooks) return;
    const view = this._rowAt((target.start + target.end) / 2);
    if (view) this._open(view);
  }

  _open(view: RowView) {
    const { row } = view;
    const was = this._was(row);
    const editor = rowEditor({ text: E.lineOf(row.words), was, done: () => void this._done(), cancel: () => this._cancel() });
    view.node.classList.add('is-editing');
    view.node.querySelector('.va-trow__words')?.replaceWith(editor.node);
    view.node.querySelector('.va-trow__aside')?.remove();
    this._editing = { view, editor };
    // The open row moves to the top of the scrolling window, as the frames draw it.
    const list = this._list;
    if (list && list.scrollHeight > list.clientHeight) list.scrollTop = view.node.offsetTop;
    if (this._caption) this._caption.textContent = EDITING_CAPTION;
    editor.input.focus();
    editor.input.setSelectionRange(editor.input.value.length, editor.input.value.length);
  }

  // Stores the open row's words when they changed; true once the row is closed.
  async _commit(): Promise<boolean> {
    const editing = this._editing;
    if (!editing) return true;
    const words = this._typed(editing);
    if (!words) {
      this._editing = null;
      this._render();
      return true;
    }
    editing.editor.setBusy(true);
    const stored = await this._hooks!.commit(words);
    if (this._editing !== editing) return false;
    if (!stored) { editing.editor.setBusy(false); return false; }
    this._edited = stored;
    this._editing = null;
    this._render();
    return true;
  }

  /** Stores the open row like Done; true once no row is open, false when storing failed and the row stays open. */
  async commitOpen(): Promise<boolean> {
    if (this._busy) return false;
    this._busy = true;
    try { return await this._commit(); } finally { this._busy = false; }
  }

  /** Takes the pencils away until the next recording's setEdit and setData; for a re-analysis under way. */
  readOnly() {
    this._hooks = null;
    this._editing = null;
    if (this._result) this._render();
  }

  /**
   * The whole transcript with the open row's words, when they changed, and closes the row; null
   * when no row is open or its words are as they were. For leaving the reading mid-edit.
   */
  takeOpenEdit(): TypedWord[] | null {
    const editing = this._editing;
    this._editing = null;
    return editing && this._typed(editing);
  }

  // The whole transcript with the open row's words; null when they are the row's own.
  _typed(editing: { view: RowView; editor: RowEditor }): TypedWord[] | null {
    const text = editing.editor.input.value;
    if (E.typedWords(text).join(' ') === E.lineOf(editing.view.row.words)) return null;
    return E.transcriptBody(this._rows.map(view => view.row), this._rows.indexOf(editing.view), text);
  }

  async _done() {
    if (this._busy || !this._editing) return;
    const start = this._editing.view.row.start;
    this._busy = true;
    const closed = await this._commit().finally(() => { this._busy = false; });
    if (closed) this._focusPencil(start);
  }

  _cancel() {
    if (this._busy || !this._editing) return;
    const start = this._editing.view.row.start;
    this._editing = null;
    this._render();
    this._focusPencil(start);
  }

  // Focus goes back to the row's pencil, and the row comes into view whole: on a phone the docked
  // timeline returns over the lower half of the screen (the page's scroll padding covers it).
  _focusPencil(time: number) {
    const view = this._rowAt(time);
    view?.node.querySelector<HTMLElement>('.va-trow__edit')?.focus({ preventScroll: true });
    view?.node.scrollIntoView?.({ block: 'nearest' }); // jsdom has none
  }

  _expand() {
    if (!this._list) return;
    this._expanded = true;
    delete this._list.dataset.collapsed;
    this._host.querySelector('.va-transcript__all')?.remove();
  }

  /** Marks the row and the word at `time` and follows them; after a seek the person made (`seek`), following starts again. */
  update(time: number, seek = false) {
    this._time = time;
    if (seek) this._follow.attach();
    this._mark(time, true);
  }

  _mark(time: number, follow: boolean) {
    const view = this._rowAt(time) ?? null;
    if (view !== this._playing) {
      this._playing?.node.classList.remove('is-playing');
      view?.node.classList.add('is-playing');
      this._playing = view;
      // A collapsed phone list opens when playback reaches a hidden row.
      if (view && follow && this._list?.dataset.collapsed !== undefined && this._rows.indexOf(view) >= PHONE_ROWS) this._expand();
    }
    const index = view ? spokenWord(view.row.words, time) : -1;
    const word = view?.words[index] ?? null;
    if (word !== this._current) {
      this._current?.classList.remove('is-current');
      word?.classList.add('is-current');
      this._current = word;
    }
    this._follow.track(view?.node ?? null, word ?? view?.node ?? null, view?.row.start ?? 0, follow);
  }

  // ↑ and ↓ with focus in the list move to the phrase before or after the focused one, or the playing one.
  _step(event: KeyboardEvent) {
    const down = event.key === 'ArrowDown';
    if ((!down && event.key !== 'ArrowUp') || event.altKey || event.ctrlKey || event.metaKey) return;
    const target = event.target as HTMLElement;
    if (!this._list?.contains(target) || typing(target)) return;
    event.preventDefault();
    const from = this._rows.findIndex(view => view.node === target.closest('.va-trow'));
    const index = from >= 0 ? from : this._playing ? this._rows.indexOf(this._playing) : -1;
    const next = this._rows[down ? index + 1 : Math.max(0, index - 1)];
    if (!next) return;
    this._seek?.(next.row.start, false);
    next.node.querySelector<HTMLElement>('.va-trow__time')?.focus({ preventScroll: true });
  }

  // Binary search for the row spanning `time`; rows are sorted and do not overlap.
  _rowAt(time: number) {
    const rows = this._rows;
    let lo = 0;
    let hi = rows.length - 1;
    while (lo <= hi) {
      const mid = (lo + hi) >>> 1;
      if (time < rows[mid].row.start) hi = mid - 1;
      else if (time > rows[mid].row.end) lo = mid + 1;
      else return rows[mid];
    }
    return undefined;
  }

  clear() {
    this._rows = [];
    this._list = null;
    this._follow.setList(null);
    this._caption = null;
    this._playing = null;
    this._current = null;
    this._editing = null;
    this._host.replaceChildren();
    this._host.hidden = true;
  }

  /** Hears a seek from the rows: a word's or a row's start, `play` when the row's time was pressed. */
  onSeek(fn: (time: number, play: boolean) => void) { this._seek = fn; }
}
