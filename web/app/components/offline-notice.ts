import { el } from '../shared/dom-helpers';
import { notice } from './notice';

// Offline notice: app-level, at the top of the surface. It lists what still works and what
// waits for a connection. Event: onDismiss from its Quiet "Got it".
export function offlineNotice(onDismiss: () => void): HTMLElement {
  return notice({
    kind: 'offline',
    title: "You're offline",
    body: el('ul', { children: [
      el('li', { text: 'Still works: Practice, analyzing, Home, Studio, Settings and backups.' }),
      el('li', { text: 'Waits for a connection: updates and Read more links.' }),
    ] }),
    actions: [{ label: 'Got it', kind: 'quiet', onPress: onDismiss }],
  });
}
