import { button } from '../components/button';
import { icon } from '../components/icons';
import { el } from '../shared/dom-helpers';

/*
 * "Whisper heard" (TRANSCRIPT-EDITING.md): pointing at or focusing a word the person changed, or
 * tapping it on a touch screen, shows Whisper's words for its row under the word, or above it where
 * the transcript's window or the screen has no room below, with "Restore this phrase" while the
 * words can be edited. It stays while the pointer or the focus is on the
 * word or on it; Escape, a press elsewhere or the rows drawing again close it.
 */

/** What a changed word's popover holds: Whisper's words for its row, and the restore, null when the words cannot be edited. */
export interface Heard {
  line: string;
  restore: (() => void) | null;
}

const SHOW_MS = 250;
const HIDE_MS = 200;
/** The popover's distance from the word. */
const GAP_PX = 4;

interface Span {
  top: number;
  bottom: number;
}

/** True when the popover goes above the word: it would pass the foot of the visible `area` below it, and fits above. */
export function heardAbove(word: Span, height: number, area: Span) {
  return word.bottom + GAP_PX + height > area.bottom && word.top - GAP_PX - height >= area.top;
}

// What the person sees of the rows: the transcript's window where it scrolls (from 640 px), inside the screen.
function visibleArea(row: HTMLElement): Span {
  const rows = row.parentElement;
  const box =
    rows && getComputedStyle(rows).overflowY !== 'visible' ? rows.getBoundingClientRect() : null;
  return {
    top: Math.max(0, box?.top ?? 0),
    bottom: Math.min(window.innerHeight, box?.bottom ?? Infinity),
  };
}

export function heardPopover(host: HTMLElement, heardOf: (word: HTMLElement) => Heard | null) {
  const text = el('p', { class: 'va-heard__text' });
  let restoreFn: (() => void) | null = null;
  const restore = button({
    label: 'Restore this phrase',
    kind: 'quiet',
    dense: true,
    onPress: () => {
      const fn = restoreFn;
      hide();
      fn?.();
    },
  });
  restore.prepend(icon('rotate-ccw', 18));
  const node = el('div', {
    class: 'va-heard',
    attrs: { role: 'group', 'aria-label': 'Whisper heard' },
    children: [text, restore],
  });
  let word: HTMLElement | null = null;
  let timer = 0;
  // Focus going back to the word after Escape leaves the popover closed.
  let muted = false;

  function show(target: HTMLElement) {
    window.clearTimeout(timer);
    const heard = heardOf(target);
    const row = target.closest<HTMLElement>('.va-trow');
    if (!heard || !row) return;
    word = target;
    restoreFn = heard.restore;
    text.textContent = 'Whisper heard: ' + (heard.line || 'no words');
    restore.hidden = heard.restore === null;
    row.append(node);
    // Under the word or above it, from the word's left, kept inside the row's width.
    const rowBox = row.getBoundingClientRect();
    const wordBox = target.getBoundingClientRect();
    const height = node.offsetHeight;
    const top = heardAbove(wordBox, height, visibleArea(row))
      ? wordBox.top - GAP_PX - height
      : wordBox.bottom + GAP_PX;
    node.style.top = Math.round(top - rowBox.top) + 'px';
    node.style.left =
      Math.round(
        Math.max(0, Math.min(wordBox.left - rowBox.left, rowBox.width - node.offsetWidth))
      ) + 'px';
  }
  function hide() {
    window.clearTimeout(timer);
    word = null;
    restoreFn = null;
    node.remove();
  }
  const later = (fn: () => void, ms: number) => {
    window.clearTimeout(timer);
    timer = window.setTimeout(fn, ms);
  };
  const changed = (target: EventTarget | null) =>
    target instanceof Element ? target.closest<HTMLElement>('.va-trow__word.is-changed') : null;
  const inside = (target: EventTarget | null) =>
    target instanceof Node && (node.contains(target) || (word?.contains(target) ?? false));

  host.addEventListener('mouseover', (event) => {
    const target = changed(event.target);
    if (target && target !== word) later(() => show(target), SHOW_MS);
    else if (target || node.contains(event.target as Node)) window.clearTimeout(timer);
  });
  host.addEventListener('mouseout', (event) => {
    if (
      (changed(event.target) || node.contains(event.target as Node)) &&
      !inside(event.relatedTarget)
    )
      later(hide, HIDE_MS);
  });
  host.addEventListener('focusin', (event) => {
    const target = changed(event.target);
    if (target && !muted) show(target);
  });
  host.addEventListener('focusout', (event) => {
    if (word && inside(event.target) && !inside(event.relatedTarget)) hide();
  });
  host.addEventListener('keydown', (event) => {
    if (event.key !== 'Escape' || !word || !inside(event.target)) return;
    const back = word;
    hide();
    muted = true;
    back.focus();
    muted = false;
  });
  document.addEventListener(
    'pointerdown',
    (event) => {
      if (word && !inside(event.target)) hide();
    },
    true
  );

  return {
    /** Shows the popover under a changed word now: a tap on a touch screen. */
    show,
    hide,
  };
}
