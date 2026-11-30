import { el } from '../shared/dom-helpers';

/*
 * A transcript row being corrected (TRANSCRIPT-EDITING.md; RECORDINGS-COMPONENTS.md, Transcript
 * row): its words as one line of text in place of the row's words, in the same type, with no
 * buttons. Enter saves the row and moves on to the next; Escape saves it and leaves; so does focus
 * leaving the text. ⌘Z undoes inside the row.
 */

interface EditorProps {
  /** The row's words as one line. */
  text: string;
  /** The accessible name, with the row's times. */
  label: string;
  next(): void;
  leave(): void;
  blur(): void;
}

// Browsers without `field-sizing` grow the text to its lines by hand.
const sizesItself =
  typeof CSS !== 'undefined' &&
  typeof CSS.supports === 'function' &&
  CSS.supports('field-sizing', 'content');

export function rowEditor(props: EditorProps): {
  input: HTMLTextAreaElement;
  place(caret: number): void;
} {
  const input = el('textarea', {
    class: 'va-trow__input',
    attrs: { rows: 1, 'aria-label': props.label, spellcheck: 'true' },
  });
  input.value = props.text;
  const fit = () => {
    if (sizesItself) return;
    input.style.height = 'auto';
    input.style.height = input.scrollHeight + 'px';
  };
  input.addEventListener('input', fit);
  input.addEventListener('keydown', (event) => {
    if (event.isComposing) return;
    if (event.key === 'Enter') {
      event.preventDefault();
      props.next();
    } else if (event.key === 'Escape') {
      event.preventDefault();
      event.stopPropagation();
      props.leave();
    }
  });
  input.addEventListener('blur', () => props.blur());
  return {
    input,
    /** Focuses the text with the caret `caret` characters in; call once it is in the page. */
    place(caret: number) {
      fit();
      input.focus({ preventScroll: true });
      const at = Math.min(caret, input.value.length);
      input.setSelectionRange(at, at);
    },
  };
}
