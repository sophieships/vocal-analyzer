import { el } from '../shared/dom-helpers';
import { icon, type IconName } from './icons';
import { openSheet } from './sheet';

/** "Delete recording" is a plain item, never red. `unavailable` disables it and says why ("needs the server"). */
export interface ActionItem { label: string; icon: IconName; onSelect(): void; unavailable?: string }

interface ActionSheetProps {
  /** The item's name, e.g. "reading-week-3.wav". */
  title: string;
  /** What the item is, as a sentence: "15 Oct, 0:03, recording". */
  caption?: string;
  items: ActionItem[];
  opener: HTMLElement;
}

// ⋯ action sheet: the item's header over 52 px menu items, each a 24 px icon in text 2 and a
// label. Choosing an item closes the sheet, then runs the item's onSelect. An unavailable item is
// disabled, with its reason under the label.
export function openActionSheet(props: ActionSheetProps): void {
  const items = props.items.map(item => {
    const node = el('button', {
      class: 'va-menu-item', attrs: { type: 'button' },
      on: { click: () => { sheet.close(); item.onSelect(); } },
      children: [icon(item.icon, 24), el('span', { class: 'va-menu-item__text', children: [
        el('span', { text: item.label }),
        item.unavailable ? el('span', { class: 'va-menu-item__note', text: item.unavailable }) : null,
      ] })],
    });
    node.disabled = !!item.unavailable;
    return node;
  });
  const sheet = openSheet({ label: props.title, opener: props.opener, className: 'va-action-sheet', content: [
    el('div', { class: 'va-sheet__header', children: [
      el('h2', { class: 'va-sheet__title', text: props.title }),
      props.caption ? el('p', { class: 'va-sheet__caption', text: props.caption }) : null,
    ] }),
    el('div', { class: 'va-menu', children: items }),
  ] });
}
