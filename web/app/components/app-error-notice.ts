import { el } from '../shared/dom-helpers';
import { notice } from './notice';

let activeNotice: HTMLElement | null = null;

export function showAppError(
  title: string,
  caption: string,
  recordingsSlot = document.querySelector<HTMLElement>('#analyzer-view:not(.hidden) #studio-notices'),
): HTMLElement {
  const node = notice({
    kind: 'error', title, caption,
    actions: [{ label: 'Dismiss', kind: 'quiet', onPress: () => {
      if (activeNotice !== host) return;
      host.remove();
      activeNotice = null;
    } }],
  });
  const setup = document.querySelector('.va-first-run__body');
  const studio = setup ? null : recordingsSlot;
  const host = studio ? node : el('div', { class: 'va-app-notice', children: [node] });
  activeNotice?.remove();
  activeNotice = host;
  if (setup) setup.prepend(host);
  else if (studio) studio.prepend(host);
  else {
    const header = document.querySelector('body > header');
    if (header) header.after(host);
    else document.body.prepend(host);
  }
  return node;
}
