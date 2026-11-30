/*
 * Following playback in the reading's transcript (RECORDINGS-COMPONENTS.md, Transcript row). What
 * follows is the transcript's own window from 640 px, or on a phone the page while the timeline is
 * docked (reading-unit.ts, followBand); elsewhere nothing moves. The line holding the word being
 * spoken sits a third of the way down, reached by a short smooth scroll each time the line changes
 * (a jump under reduced motion). Scrolling that window or page by wheel, touch, scrollbar or key
 * stops the following, and while the recording plays "Follow playback" then sits at the edge
 * nearest the playing row with an arrow and the row's time; pressing it, or any seek, follows
 * again. A seek from a press on a row's time or a word holds the pressed line where it is, since it
 * is on screen, and following goes on from the next line. Nothing moves while the caret is in the
 * transcript. The numbers are in transcript-follow-logic.ts.
 */
import { icon } from '../components/icons';
import { clock } from '../recordings-format';
import { el } from '../shared/dom-helpers';
import { bandDelta, followTop, pillPlace, SCROLL_KEYS } from './transcript-follow-logic';

/** The band of the screen the page keeps the playing line in, in viewport px. */
export interface FollowBand {
  top: number;
  bottom: number;
}

/** The pill's distance from the window's or band's edge. */
const PILL_GAP = 8;

/** Whether the person is typing in `node`: the caret is in it. */
export function typing(node: EventTarget | null): boolean {
  return (
    node instanceof HTMLElement &&
    (node.tagName === 'TEXTAREA' || node.tagName === 'INPUT' || node.isContentEditable)
  );
}

const reducedMotion = () =>
  window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false;

export class TranscriptFollow {
  /** "Follow playback", placed by the transcript after its rows. */
  readonly pill: HTMLButtonElement;
  _host: HTMLElement;
  _list: HTMLElement | null = null;
  _band: () => FollowBand | null = () => null;
  _attached = true;
  _playing = false;
  // The line last brought to its place: its top in the list's content or on the page.
  _line: number | null = null;
  _target: { row: HTMLElement; line: HTMLElement; start: number } | null = null;
  // What the pill shows and where, to write it only when that changes.
  _shown = '';

  constructor(host: HTMLElement) {
    this._host = host;
    this.pill = el('button', {
      class: 'va-btn va-btn--secondary va-btn--dense va-transcript__follow',
      attrs: { type: 'button', hidden: '' },
      on: {
        click: () => {
          this.attach();
          this._follow();
          this._place();
        },
      },
    });
    const scrolled = (event: Event) => {
      const by = this._scroller();
      if (by === 'page' || (by === 'list' && this._list!.contains(event.target as Node)))
        this._detach();
    };
    for (const type of ['wheel', 'touchmove'] as const)
      document.addEventListener(type, scrolled, { passive: true });
    document.addEventListener('keydown', (event) => {
      if (SCROLL_KEYS.has(event.key) && !typing(event.target)) scrolled(event);
    });
    // A press on the window's own box is on its scrollbar; the rows cover the rest of it.
    host.addEventListener('pointerdown', (event) => {
      if (event.target === this._list && this._scroller() === 'list') this._detach();
    });
  }

  /** The list the rows are in, after each render. */
  setList(list: HTMLElement | null) {
    this._list = list;
    this._line = null;
    this._shown = '';
  }
  setBand(band: () => FollowBand | null) {
    this._band = band;
  }
  setPlaying(on: boolean) {
    this._playing = on;
    this._place();
  }
  /** A new recording: following, with nothing yet to follow. */
  reset() {
    this._attached = true;
    this._line = null;
    this._target = null;
    this._place();
  }
  /** Follows again from the next line marked. */
  attach() {
    this._attached = true;
    this._line = null;
  }
  /** The line marked now stays where it is; following goes on from the next line. */
  hold() {
    const by = this._scroller();
    if (this._target && by) this._line = this._lineTop(by, this._target.line);
  }

  /**
   * The playing row's element, the element whose line is followed (the word being spoken, or the
   * row) and the row's start; null rows, between phrases, keep the last. With `move`, a line that
   * changed is brought to its place.
   */
  track(row: HTMLElement | null, line: HTMLElement | null, start: number, move: boolean) {
    if (row && line) this._target = { row, line, start };
    if (move && this._attached) this._follow();
    this._place();
  }

  // What follows: the list scrolling on its own, the page while a band is given, or nothing.
  _scroller(): 'list' | 'page' | null {
    const list = this._list;
    if (list && list.scrollHeight > list.clientHeight + 1) return 'list';
    return this._band() ? 'page' : null;
  }

  _detach() {
    if (!this._attached) return;
    this._attached = false;
    this._place();
  }

  // The line's top in the list's content, or on the page. A word's offsetTop counts from its row,
  // which is positioned for the open row's "Whisper heard" box, so the top is measured from the
  // list's box.
  _lineTop(by: 'list' | 'page', line: HTMLElement) {
    if (by === 'page') return Math.round(line.getBoundingClientRect().top + window.scrollY);
    const list = this._list!;
    return Math.round(
      line.getBoundingClientRect().top -
        list.getBoundingClientRect().top -
        list.clientTop +
        list.scrollTop
    );
  }

  _follow() {
    const target = this._target;
    const by = this._scroller();
    const active = document.activeElement;
    if (!target || !by || (typing(active) && this._host.contains(active))) return;
    const behavior: ScrollBehavior = reducedMotion() ? 'auto' : 'smooth';
    const top = this._lineTop(by, target.line);
    if (top === this._line) return;
    this._line = top;
    if (by === 'list') {
      const list = this._list!;
      const next = followTop(top, list.clientHeight, list.scrollHeight - list.clientHeight);
      if (typeof list.scrollTo === 'function') list.scrollTo({ top: next, behavior });
      else list.scrollTop = next;
      return;
    }
    window.scrollBy({
      top: bandDelta(target.line.getBoundingClientRect().top, this._band()!),
      behavior,
    });
  }

  _place() {
    const target = this._target;
    const by = this._scroller();
    if (this._attached || !this._playing || !target?.row.isConnected || !by) {
      this.pill.hidden = true;
      this._shown = '';
      return;
    }
    const view = by === 'list' ? this._list!.getBoundingClientRect() : this._band()!;
    const place = pillPlace(target.row.getBoundingClientRect(), view);
    const key = [
      by,
      place.edge,
      place.arrow,
      target.start,
      Math.round(view.top),
      Math.round(view.bottom),
    ].join();
    if (key === this._shown) return;
    this._shown = key;
    const time = clock(target.start) ?? '0:00';
    this.pill.replaceChildren(
      ...(place.arrow ? [icon(place.arrow === 'up' ? 'arrow-up' : 'arrow-down', 16)] : []),
      el('span', { text: 'Follow playback' }),
      el('span', { class: 'va-transcript__follow-time', text: time })
    );
    this.pill.setAttribute('aria-label', 'Follow playback, ' + time);
    this.pill.dataset.edge = place.edge;
    this.pill.toggleAttribute('data-page', by === 'page');
    this.pill.hidden = false;
    const height = this.pill.offsetHeight;
    // Against the window inside the transcript section, or fixed against the page's band.
    const top = by === 'list' ? this._list!.offsetTop : view.top;
    const length = by === 'list' ? this._list!.clientHeight : view.bottom - view.top;
    this.pill.style.top =
      Math.round(place.edge === 'top' ? top + PILL_GAP : top + length - PILL_GAP - height) + 'px';
  }
}
