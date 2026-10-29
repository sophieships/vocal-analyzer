import type { TranscriptResult } from '../application/generated';
import { clock } from '../recordings-format';
import { el } from '../shared/dom-helpers';
/**
 * SyncTranscript: the reading's "Transcript" heading and paragraph. The word being spoken is
 * marked current and the words before it spoken as playback runs; pressing a word plays from it.
 * A voiced stretch with no words (humming, a chant) reads "No words, 0:30–0:48" in its place.
 */

export class SyncTranscript {
  _container: HTMLElement;
  _words: Array<{el: HTMLSpanElement; start: number; end: number}>;
  _activeIndex: number;
  _lastSpokenIndex: number;
  _seekFn: ((time: number) => void) | null;
  constructor(containerEl: HTMLElement) {
    this._container = containerEl;
    this._words = [];       // flat array of {el, start, end}
    this._activeIndex = -1;
    this._lastSpokenIndex = -1;
    this._seekFn = null;

    this._container.addEventListener('click', (e) => {
      const wordEl = (e.target as Element).closest<HTMLElement>('.va-transcript__word');
      if (!wordEl || !this._seekFn) return;
      const time = parseFloat(wordEl.dataset.start!);
      if (!isNaN(time)) this._seekFn(time);
    });
  }

  /** Render a report's transcript, or clear the card when it has no words and no wordless stretch. */
  setData(transcript: TranscriptResult | null | undefined) {
    if (!transcript?.segments?.length && !transcript?.non_speech_spans?.length) {
      this.clear();
      return;
    }
    this._words = [];
    this._activeIndex = -1;
    this._lastSpokenIndex = -1;
    const body = el('p', { class: 'va-transcript__text' });
    const gaps = [...(transcript.non_speech_spans || [])].sort((a, b) => a.start - b.start);
    let gap = 0;
    const appendGapsBefore = (time: number) => {
      for (; gap < gaps.length && gaps[gap].start < time; gap++) {
        body.append(el('span', { class: 'va-transcript__gap',
          text: 'No words, ' + clock(gaps[gap].start) + '–' + clock(gaps[gap].end) }), ' ');
      }
    };
    for (const seg of transcript.segments) {
      appendGapsBefore(seg.start);
      const span = el('span', { class: 'va-transcript__word', text: seg.text,
        attrs: { 'data-start': seg.start, 'data-end': seg.end } });
      body.append(span, ' ');
      this._words.push({ el: span, start: seg.start, end: seg.end });
    }
    appendGapsBefore(Infinity);
    this._container.replaceChildren(el('h2', { class: 'va-section', text: 'Transcript', attrs: { id: 'transcript-title' } }), body);
    this._container.hidden = false;
  }

  /**
   * Update active word based on current playback time.
   * Uses binary search for efficiency at ~60fps.
   */
  update(currentTime: number) {
    const idx = this._findActiveIndex(currentTime);
    const lastSpokenIndex = idx === -1 ? this._findLastSpokenIndex(currentTime) : idx - 1;

    if (idx === this._activeIndex && lastSpokenIndex === this._lastSpokenIndex) return;

    // Remove active from previous
    if (this._activeIndex >= 0 && this._activeIndex < this._words.length) {
      const prev = this._words[this._activeIndex].el;
      prev.classList.remove('is-current');
      prev.classList.add('is-spoken');
    }

    if (idx === -1) {
      this._syncSpokenState(lastSpokenIndex);
    } else if (idx > this._activeIndex) {
      // Mark all words up to new index as spoken.
      const from = Math.max(0, this._activeIndex + 1);
      for (let i = from; i < idx; i++) {
        const w = this._words[i].el;
        w.classList.remove('is-current');
        w.classList.add('is-spoken');
      }
    } else if (idx < this._activeIndex) {
      // Seeking backward — preserve only the words before the new cursor.
      this._syncSpokenState(idx - 1);
    }

    this._activeIndex = idx;
    this._lastSpokenIndex = lastSpokenIndex;

    if (idx >= 0 && idx < this._words.length) {
      const active = this._words[idx].el;
      active.classList.add('is-current');
      active.classList.remove('is-spoken');
      if (this._needsScroll(active)) {
        active.scrollIntoView({ behavior: 'auto', block: 'nearest', inline: 'nearest' });
      }
    }
  }

  /** Binary search for the word spanning currentTime, or -1 if in silence. */
  _findActiveIndex(time: number) {
    const words = this._words;
    if (words.length === 0) return -1;

    let lo = 0, hi = words.length - 1;
    while (lo <= hi) {
      const mid = (lo + hi) >>> 1;
      if (time < words[mid].start) {
        hi = mid - 1;
      } else if (time > words[mid].end) {
        lo = mid + 1;
      } else {
        return mid;
      }
    }
    return -1; // silence gap
  }

  /** Binary search for the last word ending before the current time. */
  _findLastSpokenIndex(time: number) {
    const words = this._words;
    let lo = 0;
    let hi = words.length - 1;
    let lastSpoken = -1;

    while (lo <= hi) {
      const mid = (lo + hi) >>> 1;
      if (words[mid].end < time) {
        lastSpoken = mid;
        lo = mid + 1;
      } else {
        hi = mid - 1;
      }
    }

    return lastSpoken;
  }

  /** Ensure only words up to lastSpokenIndex retain the spoken state. */
  _syncSpokenState(lastSpokenIndex: number) {
    for (let i = 0; i < this._words.length; i++) {
      const word = this._words[i].el;
      word.classList.remove('is-current');
      word.classList.toggle('is-spoken', i <= lastSpokenIndex);
    }
  }

  /** Only scroll when the active word is outside the visible card viewport. */
  _needsScroll(wordEl: HTMLElement) {
    const containerRect = this._container.getBoundingClientRect();
    const wordRect = wordEl.getBoundingClientRect();
    return wordRect.top < containerRect.top || wordRect.bottom > containerRect.bottom;
  }

  /** Clear all state and DOM. */
  clear() {
    this._words = [];
    this._activeIndex = -1;
    this._lastSpokenIndex = -1;
    this._container.replaceChildren();
    this._container.hidden = true;
  }

  /** Register a click-to-seek callback. */
  onSeek(fn: (time: number) => void) {
    this._seekFn = fn;
  }
}
