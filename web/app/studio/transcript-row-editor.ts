import { button } from '../components/button';
import { icon } from '../components/icons';
import { el } from '../shared/dom-helpers';

/*
 * A transcript row in edit mode (RECORDINGS-COMPONENTS.md, Transcript row, editing): the row's
 * words in a box, then "Was:" with Whisper's words and Restore original when they differ, then
 * Cancel and Done. Enter or Done commits; Escape or Cancel leaves the row as it was.
 */

interface EditorProps {
  /** The row's words as one line. */
  text: string;
  /** Whisper's words in the row's span, when they differ from the row's. */
  was: string | null;
  done(): void;
  cancel(): void;
}

export interface RowEditor { node: HTMLElement; input: HTMLTextAreaElement; setBusy(busy: boolean): void }

export function rowEditor(props: EditorProps): RowEditor {
  const input = el('textarea', { class: 'va-trow__input', attrs: { rows: 1, 'aria-label': 'Words', spellcheck: 'true' } });
  input.value = props.text;
  input.addEventListener('keydown', event => {
    if (event.isComposing) return;
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault();
      props.done();
    } else if (event.key === 'Escape') {
      event.preventDefault();
      event.stopPropagation();
      props.cancel();
    }
  });
  const restore = props.was === null ? null : button({ label: 'Restore original', kind: 'quiet', dense: true, onPress: () => {
    input.value = props.was!;
    input.focus();
  } });
  restore?.prepend(icon('rotate-ccw', 18));
  restore?.classList.add('va-trow__restore');
  const cancel = button({ label: 'Cancel', kind: 'quiet', dense: true, onPress: props.cancel });
  const done = button({ label: 'Done', kind: 'primary', dense: true, onPress: props.done });
  const node = el('div', { class: 'va-trow__editor', children: [
    input,
    props.was === null ? null : el('p', { class: 'va-trow__was', text: 'Was: ' + (props.was || 'no words') }),
    restore,
    el('div', { class: 'va-trow__edit-actions', children: [cancel, done] }),
  ] });
  return {
    node, input,
    setBusy(busy) {
      done.disabled = busy;
      input.readOnly = busy;
    },
  };
}
