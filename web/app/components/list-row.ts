import { el } from '../shared/dom-helpers';
import { openActionSheet, type ActionItem } from './action-sheet';
import { iconButton } from './button';

/*
 * List row (DESIGN-COMPONENTS.md §5): surface 1, radius 12, 56 px min. The name and a caption
 * line, then the value slot (a value over an inline band-scale, a progress bar, or Try again) and
 * the end control (⋯, Cancel or Dismiss). Rows sit in an element with role=list; Home and the
 * Studio library build theirs on these parts. Names and captions are user text, set as text.
 */

/** A row with its state (`data-row-state`) and its id attributes. */
export function listRow(state: string, attrs: Record<string, string>, children: Array<Node | null>): HTMLElement {
  return el('div', { class: 'va-row', attrs: { ...attrs, 'data-row-state': state, role: 'listitem' }, children });
}

/** The name over its caption line. */
export function rowText(name: string, caption: Node[]): HTMLElement[] {
  return [el('span', { class: 'va-row__name', text: name }), el('span', { class: 'va-row__caption', children: caption })];
}

/** The always-visible ⋯, named for its row; `items` is read when it opens, so each item's state is current. */
export function rowMore(name: string, caption: string, items: () => ActionItem[]): HTMLElement {
  const more = iconButton('ellipsis', 'More actions for ' + name);
  more.classList.add('va-row__end');
  more.addEventListener('click', () => openActionSheet({ title: name, caption, opener: more, items: items() }));
  return more;
}

/** A progress bar whose fill equals its label, in the value slot. */
export function rowProgress(fraction: number): HTMLElement {
  const percent = Math.max(0, Math.min(100, Math.round(fraction * 100)));
  return el('div', { class: 'va-row__progress', children: [
    el('span', { class: 'va-row__bar', attrs: { 'aria-hidden': 'true' }, children: [el('i', { style: 'width:' + percent + '%' })] }),
    el('span', { class: 'va-row__pct', text: percent + ' %' }),
  ] });
}
