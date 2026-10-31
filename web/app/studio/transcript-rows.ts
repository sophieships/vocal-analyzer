import type { AnalysisReport } from '../application/contracts';
import { button } from '../components/button';
import { sectionHeader } from '../components/section-header';
import { clock } from '../recordings-format';
import { el } from '../shared/dom-helpers';
import * as T from './transcript-rows-logic';

/*
 * The reading's "Transcript" section (STUDIO.md, Reading item 5; RECORDINGS-COMPONENTS.md,
 * Transcript row): the header with its count caption, then one row per phrase: its time range,
 * its share inside the pitch band over a small bar, and its words, the ones that sat mostly
 * outside the band in bold. A wordless voiced stretch is a "No words" row. During playback the
 * row and the word being spoken are marked, and the window keeps the row in view; the time
 * plays from the phrase, a word plays from itself. On a phone the rows flow in the page, the
 * first PHONE_ROWS at first, with "Show all N rows"; from 640 px the list scrolls on its own.
 */

/** Rows a phone shows before "Show all N rows". */
export const PHONE_ROWS = 6;

interface RowView { row: T.TranscriptRow; node: HTMLElement; words: HTMLElement[] }

type Report = Pick<AnalysisReport, 'transcript' | 'timeline' | 'targets'>;

export class TranscriptRows {
  _host: HTMLElement;
  _list: HTMLElement | null = null;
  _rows: RowView[] = [];
  _playing: RowView | null = null;
  _current: HTMLElement | null = null;
  _seek: ((time: number) => void) | null = null;

  constructor(host: HTMLElement) {
    this._host = host;
    host.addEventListener('click', event => {
      const target = event.target as Element;
      const word = target.closest<HTMLElement>('.va-trow__word');
      const time = target.closest<HTMLElement>('.va-trow__time');
      const start = parseFloat((word ?? time)?.dataset.start ?? '');
      if (!isNaN(start)) this._seek?.(start);
    });
  }

  /** Renders a report's rows, or clears the section when it has no words and no wordless stretch. */
  setData(result: Report | null | undefined) {
    const rows = result ? T.transcriptRows(result) : [];
    if (!rows.length) { this.clear(); return; }
    this._playing = null;
    this._current = null;
    this._rows = rows.map(row => this._rowView(row));
    const list = el('ol', { class: 'va-transcript__rows', attrs: { 'aria-label': 'Phrases' }, children: this._rows.map(view => view.node) });
    if (rows.length > PHONE_ROWS) list.dataset.collapsed = '';
    this._list = list;
    const showAll = rows.length > PHONE_ROWS ? button({ label: 'Show all ' + rows.length + ' rows', kind: 'secondary', onPress: () => this._expand() }) : null;
    showAll?.classList.add('va-transcript__all');
    this._host.replaceChildren(
      sectionHeader({ title: 'Transcript', id: 'transcript-title', caption: T.transcriptCaption(rows) }),
      list, ...(showAll ? [showAll] : []));
    this._host.hidden = false;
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
    const words = row.words.map(word => el('span', {
      class: 'va-trow__word' + (word.outside ? ' is-outside' : ''), text: word.text, attrs: { 'data-start': word.start },
    }));
    const text = row.kind === 'no-words'
      ? el('p', { class: 'va-trow__words va-trow__words--none', text: 'No words' })
      : el('p', { class: 'va-trow__words', children: words.flatMap((node, i) => (i ? [document.createTextNode(' '), node] : [node])) });
    const node = el('li', { class: 'va-trow', attrs: { 'data-kind': row.kind }, children: [time, share, text] });
    return { row, node, words };
  }

  _expand() {
    if (!this._list) return;
    delete this._list.dataset.collapsed;
    this._host.querySelector('.va-transcript__all')?.remove();
  }

  /** Marks the row and the word at `time`, and keeps the row in the window's view. */
  update(time: number) {
    const view = this._rowAt(time) ?? null;
    if (view !== this._playing) {
      this._playing?.node.classList.remove('is-playing');
      view?.node.classList.add('is-playing');
      this._playing = view;
      if (view) this._reveal(view);
    }
    const word = view ? view.words.find((_, i) => time >= view.row.words[i].start && time <= view.row.words[i].end) ?? null : null;
    if (word !== this._current) {
      this._current?.classList.remove('is-current');
      word?.classList.add('is-current');
      this._current = word;
    }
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

  // A collapsed phone list opens when playback reaches a hidden row; a scrolling window moves
  // to the row. The page itself never scrolls for playback.
  _reveal(view: RowView) {
    const list = this._list;
    if (!list) return;
    if (list.dataset.collapsed !== undefined && this._rows.indexOf(view) >= PHONE_ROWS) this._expand();
    if (list.scrollHeight <= list.clientHeight) return;
    const top = view.node.offsetTop;
    const bottom = top + view.node.offsetHeight;
    if (top < list.scrollTop) list.scrollTop = top;
    else if (bottom > list.scrollTop + list.clientHeight) list.scrollTop = bottom - list.clientHeight;
  }

  clear() {
    this._rows = [];
    this._list = null;
    this._playing = null;
    this._current = null;
    this._host.replaceChildren();
    this._host.hidden = true;
  }

  onSeek(fn: (time: number) => void) { this._seek = fn; }
}
