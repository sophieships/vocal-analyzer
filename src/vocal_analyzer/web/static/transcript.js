/**
 * SyncTranscript — karaoke-style synchronized transcript with formant heatmap.
 *
 * Each word is color-coded by its F2 classification (masculine/androgynous/feminine)
 * and highlights in sync with audio playback.
 */

class SyncTranscript {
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
   * Build DOM spans from transcript segments with formant classification colors.
   * @param {Object} transcript - transcript object with .segments and .vowel_formants
   * @param {Object} ranges - classification ranges (needs .f2)
   */
  setData(transcript, ranges) {
    this._words = [];
    this._activeIndex = -1;
    this._lastSpokenIndex = -1;
    this._container.innerHTML = '';

    const heading = document.createElement('h2');
    heading.textContent = 'Transcript';
    this._container.appendChild(heading);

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

      // Classify by F2 formant
      const cls = this._classifyWord(seg, formantMap, ranges);
      span.classList.add('word-' + cls);

      body.appendChild(span);
      body.appendChild(document.createTextNode(' '));

      this._words.push({ el: span, start: seg.start, end: seg.end });
      wordIndex++;
    }

    this._container.appendChild(body);

    // Legend
    const legend = document.createElement('div');
    legend.className = 'transcript-legend';
    const items = [
      { color: '#4A90D9', label: 'masculine' },
      { color: '#E6C04A', label: 'androgynous' },
      { color: '#D94A8C', label: 'feminine' },
    ];
    for (const item of items) {
      const el = document.createElement('span');
      el.className = 'transcript-legend-item';
      const dot = document.createElement('span');
      dot.className = 'transcript-legend-dot';
      dot.style.background = item.color;
      el.appendChild(dot);
      el.appendChild(document.createTextNode(' ' + item.label));
      legend.appendChild(el);
    }
    this._container.appendChild(legend);

    this._container.style.display = 'block';
  }

  /**
   * Classify a word's F2 formant value.
   * Matches word against vowel_formants by matching or contained timestamps, then
   * classifies f2_median against ranges.f2.
   */
  _classifyWord(word, formantMap, ranges) {
    if (!ranges || !ranges.f2) return 'neutral';

    // Try exact key match first
    const key = word.start.toFixed(3) + ':' + word.end.toFixed(3);
    const vf = formantMap.get(key);
    if (vf && vf.f2_median != null) {
      return classify(vf.f2_median, ranges.f2);
    }

    // Fallback: find any vowel formant fully contained within this word's time range.
    for (const [, entry] of formantMap) {
      const s = entry.segment;
      if (s.start >= word.start && s.end <= word.end && entry.f2_median != null) {
        return classify(entry.f2_median, ranges.f2);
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

  /** Ensure only words up to lastSpokenIndex retain the spoken state. */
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
    this._container.innerHTML = '';
    this._container.style.display = 'none';
  }

  /** Register a click-to-seek callback. */
  onSeek(fn) {
    this._seekFn = fn;
  }
}
