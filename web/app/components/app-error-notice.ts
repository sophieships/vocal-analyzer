import { el } from '../shared/dom-helpers';
import { notice } from './notice';
import { focusBeforeNoticeRemoval, hasOpenSheet, placeSheetNotice } from './sheet';

let appErrorSlot: HTMLDivElement | undefined;

export function showAppError(title: string, caption: string): HTMLElement {
  const slot = (appErrorSlot ??= el('div', {
    class: 'va-app-notice',
    attrs: { id: 'app-error-notice' },
  }));
  const node = notice({
    kind: 'error',
    title,
    caption,
    actions: [
      {
        label: 'Dismiss',
        kind: 'quiet',
        onPress: () => {
          focusBeforeNoticeRemoval(node);
          node.remove();
          if (!slot.firstChild) slot.remove();
        },
      },
    ],
  });
  slot.replaceChildren(node);
  if (!slot.isConnected) {
    const header = document.querySelector('body > header');
    if (header) header.after(slot);
    else document.body.prepend(slot);
  }
  placeSheetNotice(slot);
  if (hasOpenSheet()) node.querySelector('button')?.focus();
  return node;
}
