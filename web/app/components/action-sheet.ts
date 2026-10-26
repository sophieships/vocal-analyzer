import { el } from '../shared/dom-helpers';
import { icon, type IconName } from './icons';
import { openSheet } from './sheet';

interface ActionSheetProps {
  /** The item's name, e.g. "reading-week-3.wav". */
  title: string;
  /** What the item is, as a sentence: "15 Oct, 0:03, recording". */
  caption?: string;
  /** "Delete recording" is a plain item, never red. */
  items: Array<{ label: string; icon: IconName; onSelect(): void }>;
  opener: HTMLElement;
}

// ⋯ action sheet: the item's header over 52 px menu items, each a 24 px icon in text 2 and a
// label. Choosing an item closes the sheet, then runs the item's onSelect.
export function openActionSheet(props: ActionSheetProps): void {
  const items = props.items.map(item => el('button', {
    class: 'va-menu-item', attrs: { type: 'button' },
    on: { click: () => { sheet.close(); item.onSelect(); } },
    children: [icon(item.icon, 24), el('span', { text: item.label })],
  }));
  const sheet = openSheet({ label: props.title, opener: props.opener, className: 'va-action-sheet', content: [
    el('div', { class: 'va-sheet__header', children: [
      el('h2', { class: 'va-sheet__title', text: props.title }),
      props.caption ? el('p', { class: 'va-sheet__caption', text: props.caption }) : null,
    ] }),
    el('div', { class: 'va-menu', children: items }),
  ] });
}
