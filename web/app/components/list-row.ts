import { el } from '../shared/dom-helpers';
import { iconButton } from './button';

/*
 * Recording row (RECORDINGS-COMPONENTS.md): surface 1, radius 12, 56 px min. The name and a
 * caption line, then the value slot (a value over an inline band-scale, a progress bar, Try again
 * or Re-analyze) and the end control (the trash, Cancel or Dismiss). Rows sit in an element with
 * role=list; the Recordings library builds its rows on these parts. Names and captions are user
 * text, set as text.
 */

/** A row with its state (`data-row-state`) and its id attributes. */
export function listRow(
  state: string,
  attrs: Record<string, string>,
  children: Array<Node | null>
): HTMLElement {
  return el('div', {
    class: 'va-row',
    attrs: { ...attrs, 'data-row-state': state, role: 'listitem' },
    children,
  });
}

/** The name over its caption line. */
export function rowText(name: string, caption: Node[]): HTMLElement[] {
  return [
    el('span', { class: 'va-row__name', text: name }),
    el('span', { class: 'va-row__caption', children: caption }),
  ];
}

/**
 * The always-visible trash, "Delete <name>", which opens the delete prompt. Disabled with the
 * reason as its title while a delete cannot be sent (`unavailable`, "Needs the server").
 */
export function rowDelete(
  name: string,
  onPress: (opener: HTMLButtonElement) => void,
  unavailable?: string
): HTMLElement {
  const remove = iconButton('trash-2', 'Delete ' + name) as HTMLButtonElement;
  remove.classList.add('va-row__end', 'va-row__delete');
  if (unavailable) {
    remove.disabled = true;
    remove.title = unavailable;
  }
  remove.addEventListener('click', () => onPress(remove));
  return remove;
}

/** A progress bar whose fill equals its label, in the value slot. */
export function rowProgress(fraction: number): HTMLElement {
  const percent = Math.max(0, Math.min(100, Math.round(fraction * 100)));
  return el('div', {
    class: 'va-row__progress',
    children: [
      el('span', {
        class: 'va-row__bar',
        attrs: { 'aria-hidden': 'true' },
        children: [el('i', { style: 'width:' + percent + '%' })],
      }),
      el('span', { class: 'va-row__pct', text: percent + '%' }),
    ],
  });
}
