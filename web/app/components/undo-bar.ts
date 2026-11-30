import { el } from '../shared/dom-helpers';
import { button } from './button';

interface UndoBarProps {
  onUndo(this: void): void;
  /** True while the pointer is over the bar or focus is in it, so its timer can pause. */
  onHold(held: boolean): void;
}

// Undo bar: "Deleted reading-week-3.wav" with a Quiet Undo and a 3 px life line that runs out
// over --undo-window, and stops while the bar is held. Events: onUndo and onHold(held).
export function undoBar(props: UndoBarProps) {
  const text = el('span', { class: 'va-undo__text' });
  const undo = button({ label: 'Undo', kind: 'quiet', dense: true, onPress: props.onUndo });
  const root = el('div', {
    class: 'va-undo',
    attrs: { role: 'status', hidden: '' },
    children: [text, undo],
  });
  let hovered = false;
  let focused = false;
  // Focus the page moved onto Undo (focusUndo) holds nothing until the person moves it.
  let placed = false;
  function report() {
    root.toggleAttribute('data-held', hovered || focused);
    props.onHold(hovered || focused);
  }
  root.addEventListener('mouseenter', () => {
    hovered = true;
    report();
  });
  root.addEventListener('mouseleave', () => {
    hovered = false;
    report();
  });
  root.addEventListener('focusin', () => {
    if (placed) return;
    focused = true;
    report();
  });
  root.addEventListener('focusout', (event) => {
    if (root.contains(event.relatedTarget as Node | null)) return;
    placed = false;
    focused = false;
    report();
  });
  return {
    root,
    undoButton: undo,
    isHeld: () => hovered || focused,
    /** Moves focus to Undo when the row it was on is gone; this focus does not hold the bar. */
    focusUndo() {
      placed = true;
      undo.focus();
    },
    /** Shows the bar with its message and a full life line. */
    show(message: string) {
      text.textContent = message;
      root.replaceChildren(
        text,
        undo,
        el('span', { class: 'va-undo__life', attrs: { 'aria-hidden': 'true' } })
      );
      root.hidden = false;
    },
    /** Hides the bar and lets go of its hold: a hidden bar gets no mouseleave or focusout. */
    hide() {
      root.hidden = true;
      text.textContent = '';
      hovered = false;
      focused = false;
      placed = false;
      report();
    },
  };
}
