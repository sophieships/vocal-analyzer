import type { AnalysisReport } from '../application/contracts';
import { button } from '../components/button';
import { sectionHeader } from '../components/section-header';
import { clockSpan } from '../recordings-format';
import { el } from '../shared/dom-helpers';
import { TranscriptEditing, type RowView } from './transcript-editing';
import { TranscriptFollow, typing, type FollowBand } from './transcript-follow';
import { spokenWord } from './transcript-follow-logic';
import * as T from './transcript-rows-logic';

/*
 * The reading's "Transcript" section (STUDIO.md, Reading item 4; RECORDINGS-COMPONENTS.md,
 * Transcript row): the header with its count caption, then one row per phrase: its time range,
 * its share inside the pitch band over a small bar, and its words, the ones that sat mostly
 * outside the band in bold unless most of the take's words did. A wordless voiced stretch is a "No words" row. During playback the
 * row and the word being spoken are marked and followed (transcript-follow.ts); the time plays the
 * phrase, a word seeks to itself, and with focus in the list ↑ and ↓ move to the phrase before or
 * after. On a phone the rows flow in the page, the first PHONE_ROWS at first (a "No words" row
 * counting as half), with "Show all N rows"; from 640 px the list scrolls on its own.
 *
 * The rows read the person's edited words once there are any; correcting them in place, the
 * changed words' underline and the header's editing controls are transcript-editing.ts.
 */

/** Rows a phone shows before "Show all N rows", a "No words" row counting as half. */
const PHONE_ROWS = 6;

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
  // Set while a press in the rows seeks (_seekFromPress).
  _pressing = false;
  _follow: TranscriptFollow;
  _onRows: ((rows: T.TranscriptRow[]) => void) | null = null;
  _result: Report | null = null;
  _expanded = false;
  // The rows a collapsed phone list shows.
  _shown = 0;
  // Set while most of the take's words sat outside the band, when no word is bold.
  _plain = false;
  _time = -1;
  readonly editing: TranscriptEditing;

  constructor(host: HTMLElement) {
    this._host = host;
    this._follow = new TranscriptFollow(host);
    this.editing = new TranscriptEditing(host, {
      views: () => this._rows,
      result: () => this._result,
      render: () => this._render(),
      redraw: (index) => this._redraw(index),
      seek: (time) => this._seekFromPress(time, false),
    });
    host.addEventListener('click', (event) => {
      const target = event.target as Element;
      const time = target.closest<HTMLElement>('.va-trow__time');
      if (time) {
        this._seekFromPress(parseFloat(time.dataset.start ?? ''), true);
        return;
      }
      if (this.editing.click(event)) return;
      const start = parseFloat(target.closest<HTMLElement>('.va-trow__word')?.dataset.start ?? '');
      if (!isNaN(start)) this._seekFromPress(start, false);
    });
    host.addEventListener('keydown', (event) => this._step(event));
  }

  /** Whether the recording is playing: "Follow playback" shows only then. */
  setPlaying(on: boolean) {
    this._follow.setPlaying(on);
  }

  /** On a phone, the band of the screen the page keeps the playing line in, or null while the page does not follow (reading-unit.ts). */
  setFollowBand(band: () => FollowBand | null) {
    this._follow.setBand(band);
  }

  /** Hears the rows each time they render: the report's words, or the person's stored words in their place. */
  onRows(fn: (rows: T.TranscriptRow[]) => void) {
    this._onRows = fn;
  }

  /** Renders a report's rows, or clears the section when it has no words and no wordless stretch. */
  setData(result: Report | null | undefined) {
    this._result = result ?? null;
    this._time = -1;
    this._follow.reset();
    this._expanded = false;
    this._list = null;
    this._render();
  }

  _render() {
    const result = this._result;
    const rows = result ? T.transcriptRows(result, this.editing.words(result)) : [];
    this._onRows?.(rows);
    if (!result || !rows.length) {
      this.clear();
      return;
    }
    const focus = this._focus();
    this._playing = null;
    this._current = null;
    this.editing.drawing(rows);
    this._plain = T.mostlyOutside(rows);
    this._shown = T.rowsWithin(rows, PHONE_ROWS);
    this._rows = rows.map((row, i) => this._rowView(row, i));
    const collapsed = this._shown < rows.length && !this._expanded && !this.editing.touchEditing;
    const previous = this._list;
    const list = el('ol', {
      class: 'va-transcript__rows',
      attrs: { 'aria-label': 'Phrases' },
      children: this._rows.map((view) => view.node),
    });
    if (collapsed) list.dataset.collapsed = '';
    this._list = list;
    const showAll = collapsed
      ? button({
          label: 'Show all ' + rows.length + ' rows',
          kind: 'secondary',
          onPress: () => this._expand(),
        })
      : null;
    showAll?.classList.add('va-transcript__all');
    const header = sectionHeader({
      title: 'Transcript',
      id: 'transcript-title',
      caption: this.editing.caption(rows),
      controls: this.editing.controls(),
    });
    this._host.toggleAttribute('data-editing', this.editing.touchEditing);
    this._host.replaceChildren(header, list, this._follow.pill, ...(showAll ? [showAll] : []));
    this._follow.setList(list);
    if (previous) list.scrollTop = previous.scrollTop;
    this._host.hidden = false;
    focus();
    if (this._time >= 0) this._mark(this._time, false);
  }

  // What has focus in the transcript, to focus again once it draws: the same control, or the time
  // of the row at the same place in the recording.
  _focus(): () => void {
    const active = document.activeElement as HTMLElement | null;
    if (!active || active === document.body || !this._host.contains(active)) return () => {};
    const row = this._rows.find((view) => view.node.contains(active))?.row;
    return () => {
      if (!row) {
        if (active.isConnected) active.focus({ preventScroll: true });
        return;
      }
      const view = this._rowAt((row.start + row.end) / 2);
      view?.node.querySelector<HTMLElement>('.va-trow__time')?.focus({ preventScroll: true });
    };
  }

  _rowView(row: T.TranscriptRow, index: number): RowView {
    const range = clockSpan(row.start, row.end);
    const time = el('button', {
      class: 'va-trow__time',
      text: range,
      attrs: { type: 'button', 'data-start': row.start, 'aria-label': 'Play ' + range },
    });
    const pct = row.inBand === null ? null : Math.round(row.inBand * 100);
    const fill = el('span', { class: 'va-trow__fill' });
    if (pct !== null) fill.style.width = pct + '%';
    const share = el('span', {
      class: 'va-trow__share',
      children:
        pct === null
          ? []
          : [
              el('span', { class: 'va-trow__pct', text: pct + '% inside' }),
              el('span', {
                class: 'va-trow__bar',
                attrs: { 'aria-hidden': 'true' },
                children: [fill],
              }),
            ],
    });
    const shown = this.editing.shown(row, index);
    const words = shown.words.map((word) =>
      el('span', {
        class:
          'va-trow__word' +
          (word.outside && !this._plain ? ' is-outside' : '') +
          (word.changed ? ' is-changed' : '') +
          (word.unsure ? ' is-unsure' : ''),
        text: word.text,
        attrs: { 'data-start': word.start },
      })
    );
    const text = !shown.words.length
      ? el('p', { class: 'va-trow__words va-trow__words--none', text: 'No words' })
      : el('p', {
          class: 'va-trow__words',
          children: words.flatMap((node, i) =>
            i && !shown.words[i].joins_previous ? [document.createTextNode(' '), node] : [node]
          ),
        });
    this.editing.decorate(text);
    // A collapsed phone list hides the rows past the first it shows.
    const node = el('li', {
      class: 'va-trow',
      attrs: { 'data-kind': row.kind, ...(index >= this._shown ? { 'data-beyond': '' } : {}) },
      children: [time, share, text],
    });
    // Whisper's words, or words typed and not yet saved, are not the row's: playback marks the row alone.
    return { row, node, words: shown.marked ? words : [] };
  }

  // Draws row `index` again in place, keeping the focus on its time.
  _redraw(index: number) {
    const old = this._rows[index];
    if (!old) return;
    const focused =
      old.node.contains(document.activeElement) &&
      document.activeElement?.matches('.va-trow__time');
    const view = this._rowView(old.row, index);
    old.node.replaceWith(view.node);
    if (this._playing === old) {
      this._playing = null;
      this._current = null;
    }
    this._rows[index] = view;
    if (focused)
      view.node.querySelector<HTMLElement>('.va-trow__time')?.focus({ preventScroll: true });
    if (this._time >= 0) this._mark(this._time, false);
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
    this._mark(time, !this._pressing);
    if (this._pressing) this._follow.hold();
  }

  // A seek from a press on a row's time or a word. The pressed line is on screen, so the window
  // keeps its place while the seek marks it, and following goes on from the next line.
  _seekFromPress(time: number, play: boolean) {
    this._pressing = true;
    try {
      this._seek?.(time, play);
    } finally {
      this._pressing = false;
    }
  }

  _mark(time: number, follow: boolean) {
    const view = this._rowAt(time) ?? null;
    if (view !== this._playing) {
      this._playing?.node.classList.remove('is-playing');
      view?.node.classList.add('is-playing');
      this._playing = view;
      // A collapsed phone list opens when playback reaches a hidden row.
      if (
        view &&
        follow &&
        this._list?.dataset.collapsed !== undefined &&
        this._rows.indexOf(view) >= this._shown
      )
        this._expand();
    }
    const index = view ? spokenWord(view.row.words, time) : -1;
    const word = view?.words[index] ?? null;
    if (word !== this._current) {
      this._current?.classList.remove('is-current');
      word?.classList.add('is-current');
      this._current = word;
    }
    this._follow.track(
      view?.node ?? null,
      word ?? view?.node ?? null,
      view?.row.start ?? 0,
      follow
    );
  }

  // ↑ and ↓ with focus in the list move to the phrase before or after the focused one, or the playing one.
  _step(event: KeyboardEvent) {
    const down = event.key === 'ArrowDown';
    if ((!down && event.key !== 'ArrowUp') || event.altKey || event.ctrlKey || event.metaKey)
      return;
    const target = event.target as HTMLElement;
    if (!this._list?.contains(target) || typing(target)) return;
    event.preventDefault();
    const from = this._rows.findIndex((view) => view.node === target.closest('.va-trow'));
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
    this._host.replaceChildren();
    this._host.hidden = true;
    this.editing.cleared();
  }

  /** Hears a seek from the rows: a word's or a row's start, `play` when the row's time was pressed. */
  onSeek(fn: (time: number, play: boolean) => void) {
    this._seek = fn;
  }
}
