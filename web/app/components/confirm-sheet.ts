import { el } from '../shared/dom-helpers';
import { button } from './button';
import { icon, type IconName } from './icons';
import { openSheet } from './sheet';

interface ConfirmRequest {
  /** Names the thing: "Delete 2 stored files?" */
  title: string;
  /** Says exactly what is lost. */
  body: string;
  /** The confirming button: "Delete 2 files". */
  confirmLabel: string;
  /** An icon before the confirming label (the delete prompts' trash). */
  confirmIcon?: IconName;
  /** The keeping button; "Keep it" when left out. */
  cancelLabel?: string;
  /** Primary makes the confirming button the view's one action, for a choice that loses nothing either way. */
  confirmKind?: 'primary' | 'secondary';
  /** From 640 px a centered dialog over the scrim (the delete prompts) instead of a popover at the opener. */
  dialog?: boolean;
}

// Confirm sheet: where undo cannot exist, or for a choice to make once. Both buttons are
// Secondary unless the request makes the confirming one Primary; the keeping one is first and
// focused, and nothing is red. Resolves true only for the confirming button; the keeping
// button, Esc and the scrim keep the data and resolve false.
export function confirmSheet(
  request: ConfirmRequest,
  opener: HTMLElement | null = document.activeElement as HTMLElement | null
): Promise<boolean> {
  return new Promise((resolve) => {
    let confirmed = false;
    const keep = button({
      label: request.cancelLabel ?? 'Keep it',
      kind: 'secondary',
      onPress: () => sheet.close(),
    });
    const confirm = button({
      label: request.confirmLabel,
      kind: request.confirmKind ?? 'secondary',
      onPress: () => {
        confirmed = true;
        sheet.close();
      },
    });
    if (request.confirmIcon) confirm.prepend(icon(request.confirmIcon, 18));
    const sheet = openSheet({
      label: request.title,
      opener,
      initialFocus: keep,
      anchored: !request.dialog,
      onClose: () => resolve(confirmed),
      className: 'va-confirm' + (request.dialog ? ' va-sheet--dialog' : ''),
      content: [
        el('h2', { class: 'va-sheet__title', text: request.title }),
        el('p', { class: 'va-sheet__body', text: request.body }),
        el('div', { class: 'va-confirm__actions', children: [keep, confirm] }),
      ],
    });
  });
}
