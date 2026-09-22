/**
 * SyncTranscript — karaoke-style synchronized transcript with descriptive resonance cues.
 *
 * Words with measured vowel-formant data are highlighted descriptively rather than
 * being mapped onto gendered F2 categories.
 */

export class SyncTranscript {
  constructor(containerEl) {
    this._container = containerEl;
    this._words = [];       // flat array of {el, start, end}
    this._activeIndex = -1;
    this._lastSpokenIndex = -1;
    this._seekFn = null;

    this._container.addEventListener('click', (e) => {
      const wordEl = e.target.closest('.transcript-word');
      if (!wordEl || !this._seekFn) return;
      const time = parseFloat(wordEl.dataset.start);
      if (!isNaN(time)) this._seekFn(time);
    });
  }

  /**
   * Build DOM spans from transcript segments with descriptive resonance colors.
   * @param {Object} transcript - transcript object with .segments and .vowel_formants
   * @param {Object} ranges - unused here; accepted for interface compatibility
   */
  setData(transcript, ranges) {
    this._words = [];
    this._activeIndex = -1;
    this._lastSpokenIndex = -1;
    this._container.replaceChildren();

    // Header row: kicker-style heading, the seek affordance, and a ⓘ that
    // folds the old always-on color legend into an on-demand explainer.
    const header = document.createElement('div');
    header.className = 'transcript-header';
    const heading = document.createElement('h2');
    heading.textContent = 'Transcript';
    header.appendChild(heading);

    const aside = document.createElement('span');
    aside.className = 'transcript-hint';
    aside.appendChild(document.createTextNode('click a word to seek'));
    const infoBtn = document.createElement('button');
    infoBtn.type = 'button';
    infoBtn.className = 'info-btn';
    infoBtn.textContent = 'i';
    infoBtn.setAttribute('aria-expanded', 'false');
    infoBtn.setAttribute('aria-label', 'Explain the transcript colors');
    infoBtn.title = 'What do the colors mean?';
    aside.appendChild(infoBtn);
    header.appendChild(aside);
    this._container.appendChild(header);

    const help = document.createElement('p');
    help.className = 'transcript-help';
    help.textContent =
      'Amber words carry a measured vowel resonance; grey words have no '
      + 'measurement. Words brighten as they are spoken.';
    help.setAttribute('hidden', '');
    infoBtn.addEventListener('click', () => {
      const opening = help.hasAttribute('hidden');
      if (opening) help.removeAttribute('hidden');
      else help.setAttribute('hidden', '');
      infoBtn.setAttribute('aria-expanded', opening ? 'true' : 'false');
    });
    this._container.appendChild(help);

    const body = document.createElement('p');
    body.className = 'transcript-body';

    // Build a lookup from (start, end) -> vowel formant data
    // Each vowel_formant has {segment: {text, start, end}, f2_median, ...}
    const formantMap = new Map();
    if (transcript.vowel_formants) {
      for (const vf of transcript.vowel_formants) {
        const seg = vf.segment;
        const key = seg.start.toFixed(3) + ':' + seg.end.toFixed(3);
        formantMap.set(key, vf);
      }
    }

    // Segments are flat: [{text, start, end}, ...]
    let wordIndex = 0;
    for (const seg of transcript.segments) {
      const span = document.createElement('span');
      span.className = 'transcript-word';
      span.dataset.index = wordIndex;
      span.dataset.start = seg.start;
      span.dataset.end = seg.end;
      span.textContent = seg.text;

      // Mark whether this word has measured vowel-formant data.
      const cls = this._classifyWord(seg, formantMap);
      span.classList.add('word-' + cls);

      body.appendChild(span);
      body.appendChild(document.createTextNode(' '));

      this._words.push({ el: span, start: seg.start, end: seg.end });
      wordIndex++;
    }

    this._container.appendChild(body);

    this._container.style.display = 'block';
  }

  /**
   * Describe whether a word has measured per-word formant data.
   * Matches word against vowel_formants by matching or contained timestamps, then
   * returns a descriptive token rather than a gender category.
   */
  _classifyWord(word, formantMap) {
    // Try exact key match first
    const key = word.start.toFixed(3) + ':' + word.end.toFixed(3);
    const vf = formantMap.get(key);
    if (vf && vf.f2_median != null) {
      return 'measured';
    }

    // Fallback: find any vowel formant fully contained within this word's time range.
    for (const [, entry] of formantMap) {
      const s = entry.segment;
      if (s.start >= word.start && s.end <= word.end && entry.f2_median != null) {
        return 'measured';
      }
    }

    return 'neutral';
  }

  /**
   * Update active word based on current playback time.
   * Uses binary search for efficiency at ~60fps.
   */
  update(currentTime) {
    const idx = this._findActiveIndex(currentTime);
    const lastSpokenIndex = idx === -1 ? this._findLastSpokenIndex(currentTime) : idx - 1;

    if (idx === this._activeIndex && lastSpokenIndex === this._lastSpokenIndex) return;

    // Remove active from previous
    if (this._activeIndex >= 0 && this._activeIndex < this._words.length) {
      const prev = this._words[this._activeIndex].el;
      prev.classList.remove('active');
      prev.classList.add('spoken');
    }

    if (idx === -1) {
      this._syncSpokenState(lastSpokenIndex);
    } else if (idx > this._activeIndex) {
      // Mark all words up to new index as spoken.
      const from = Math.max(0, this._activeIndex + 1);
      for (let i = from; i < idx; i++) {
        const w = this._words[i].el;
        w.classList.remove('active');
        w.classList.add('spoken');
      }
    } else if (idx < this._activeIndex) {
      // Seeking backward — preserve only the words before the new cursor.
      this._syncSpokenState(idx - 1);
    }

    this._activeIndex = idx;
    this._lastSpokenIndex = lastSpokenIndex;

    if (idx >= 0 && idx < this._words.length) {
      const active = this._words[idx].el;
      active.classList.add('active');
      active.classList.remove('spoken');
      if (this._needsScroll(active)) {
        active.scrollIntoView({ behavior: 'auto', block: 'nearest', inline: 'nearest' });
      }
    }
  }

  /** Binary search for the word spanning currentTime, or -1 if in silence. */
  _findActiveIndex(time) {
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
  _findLastSpokenIndex(time) {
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

  /**
   * Ensure only words up to lastSpokenIndex retain the spoken state.
   *
   * This is intentionally O(n) on word count rather than incrementally
   * diffed. The early-exit guard at the top of update()
   * (`if (idx === this._activeIndex && lastSpokenIndex === this._lastSpokenIndex) return;`)
   * means _syncSpokenState only runs on a real cursor transition — not
   * on every timeupdate event — so the linear cost is amortized to once
   * per spoken word, which stays fine even on long transcripts. A
   * smarter incremental diff would be measurably faster but harder to
   * keep correct under seek-backward, so we trade per-update cost for
   * implementation clarity.
   */
  _syncSpokenState(lastSpokenIndex) {
    for (let i = 0; i < this._words.length; i++) {
      const word = this._words[i].el;
      word.classList.remove('active');
      if (i <= lastSpokenIndex) {
        word.classList.add('spoken');
      } else {
        word.classList.remove('spoken');
      }
    }
  }

  /** Only scroll when the active word is outside the visible card viewport. */
  _needsScroll(wordEl) {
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
    this._container.style.display = 'none';
  }

  /** Register a click-to-seek callback. */
  onSeek(fn) {
    this._seekFn = fn;
  }
}
