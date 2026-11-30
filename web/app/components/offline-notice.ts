import { el } from '../shared/dom-helpers';
import { notice } from './notice';
import { focusBeforeNoticeRemoval, placeSheetNotice } from './sheet';

// Offline notice: app-level, at the top of the surface. It lists what still works and what
// waits for a connection. Event: onDismiss from its Quiet "Got it".
function offlineNotice(onDismiss: () => void): HTMLElement {
  return notice({
    kind: 'offline',
    title: "You're offline",
    body: el('ul', {
      children: [
        el('li', {
          text: 'Still works: Practice, analyzing, Recordings, Progress, Settings and backups.',
        }),
        el('li', { text: 'Waits for a connection: updates and Read more links.' }),
      ],
    }),
    actions: [{ label: 'Got it', kind: 'quiet', onPress: onDismiss }],
  });
}

/**
 * The offline notice's place at the top of the surface, after `anchor`: it opens the first
 * time sync() finds the connection gone, Got it closes it, sync() closes it when the
 * connection returns, and reopen() opens it again while offline (the header's Offline chip).
 */
export function offlineNoticeSlot(anchor: Element, isOnline: () => boolean) {
  const slot = el('div', { class: 'va-app-notice' });
  const hide = () => {
    focusBeforeNoticeRemoval(card);
    card.remove();
    slot.remove();
  };
  const card = offlineNotice(hide);
  let shown = false;
  const reopen = () => {
    if (isOnline()) return;
    anchor.after(slot);
    slot.append(card);
    placeSheetNotice(card);
  };
  return {
    sync() {
      if (isOnline()) hide();
      else if (!shown) {
        shown = true;
        reopen();
      }
    },
    reopen,
  };
}
