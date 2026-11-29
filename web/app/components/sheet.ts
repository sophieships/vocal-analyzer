import { el } from '../shared/dom-helpers';

interface SheetProps {
  /** The dialog's accessible name. */
  label: string;
  content: Array<Node | null>;
  /** Focus returns here when the sheet closes; wider than 640 px the sheet is anchored to it while it is on screen. */
  opener: HTMLElement | null;
  /** The control focused on open; the first focusable one when left out. */
  initialFocus?: HTMLElement;
  /** A modifier class for the panel, e.g. "va-confirm". */
  className?: string;
  /** False keeps the sheet off the opener from 640 px (a centered dialog, styled by the caller's class). */
  anchored?: boolean;
  /** What the sheet explains, such as a metric's row with its value: the popover opens under or over
   *  it instead of the opener alone, and the bottom sheet scrolls it into view above itself. */
  explains?: HTMLElement | null;
  onClose?(): void;
}

// Bottom sheet: the base of the Confirm, action and Explain sheets. A modal dialog on a
// full-screen scrim with a handle; focus moves in and Tab stays inside. Esc or one tap on the
// scrim closes it and focus returns to the opener. Wider than 640 px the same content opens as
// a popover anchored to the opener. Event: onClose, once, however it closed.
export function openSheet(props: SheetProps): { panel: HTMLDialogElement; close(): void } {
  const panel = el('dialog', {
    class: 'va-sheet' + (props.className ? ' ' + props.className : ''),
    attrs: { 'aria-label': props.label },
    children: [el('span', { class: 'va-sheet__handle', attrs: { 'aria-hidden': 'true' } }), ...props.content],
  });

  const lifetime = new window.AbortController();
  const { signal } = lifetime;
  panel.addEventListener('close', () => {
    lifetime.abort();
    panel.remove();
    if (props.opener?.isConnected) props.opener.focus();
    props.onClose?.();
  }, { signal });

  // Backdrop events target the dialog itself, as do presses in its padding.
  function outsidePanel(event: MouseEvent) {
    if (event.target !== panel) return false;
    const { left, right, top, bottom } = panel.getBoundingClientRect();
    return event.clientX < left || event.clientX >= right || event.clientY < top || event.clientY >= bottom;
  }
  let startedOutside = false;
  panel.addEventListener('pointerdown', event => { startedOutside = outsidePanel(event); }, { signal });
  panel.addEventListener('click', event => {
    if (startedOutside && outsidePanel(event)) panel.close();
  }, { signal });

  if (props.anchored !== false) anchor(panel, props.opener, props.explains ?? props.opener);
  if (props.initialFocus) props.initialFocus.autofocus = true;
  document.body.appendChild(panel);
  panel.showModal();
  unanchorIfClipped(panel);
  if (props.explains && !panel.classList.contains('va-sheet--anchored')) keepAbove(panel, props.explains);
  return { panel, close: () => panel.close() };
}

// The popover opens under what it explains (the opener, or the row given as `explains`), or over
// it when that sits low on the screen; over an opener inside a bar fixed to the window's foot (the
// transport) it clears the bar. Its left edge sits on the opener's, or its right edge on the
// opener's when the opener is in the right half. An opener off the screen or with no box, such as
// a hidden file input, leaves the bottom sheet, and so does a popover too tall for the room above
// or under what it explains (unanchorIfClipped).
const POPOVER_WIDTH = 360;
function anchor(panel: HTMLElement, opener: HTMLElement | null, around: HTMLElement | null) {
  if (!opener || !around || !window.matchMedia?.('(min-width: 640px)').matches) return;
  const box = opener.getBoundingClientRect();
  if (!box.width || !box.height || box.bottom <= 0 || box.top >= window.innerHeight) return;
  const clear = around.getBoundingClientRect();
  panel.classList.add('va-sheet--anchored');
  // From the opener toward the page's end, staying in the opener's column; back from it when the window ends first.
  const left = box.left + POPOVER_WIDTH + 16 > window.innerWidth ? box.right - POPOVER_WIDTH : box.left;
  panel.style.setProperty('--sheet-left', Math.max(16, Math.min(left, window.innerWidth - POPOVER_WIDTH - 16)) + 'px');
  if (clear.bottom < window.innerHeight * 0.6) panel.style.setProperty('--sheet-top', clear.bottom + 8 + 'px');
  else panel.style.setProperty('--sheet-bottom', window.innerHeight - (barTop(opener) ?? clear.top) + 8 + 'px');
}

// The bottom sheet scrolls what it explains to just above its top edge when the sheet covers it.
// The sheet's layout height is read, because its entrance animation moves its box.
function keepAbove(panel: HTMLElement, target: HTMLElement) {
  const room = window.innerHeight - panel.offsetHeight - 8;
  const box = target.getBoundingClientRect();
  if (box.top >= 0 && box.bottom <= room) return;
  target.style.scrollMarginBottom = window.innerHeight - room + 'px';
  target.scrollIntoView({ block: 'end' });
  target.style.removeProperty('scroll-margin-bottom');
}

// The top of the sticky or fixed bar the opener sits in, if any.
function barTop(opener: HTMLElement): number | null {
  for (let node = opener.parentElement; node; node = node.parentElement) {
    const position = getComputedStyle(node).position;
    if (position === 'sticky' || position === 'fixed') return node.getBoundingClientRect().top;
  }
  return null;
}

function unanchorIfClipped(panel: HTMLElement) {
  if (!panel.classList.contains('va-sheet--anchored')) return;
  const box = panel.getBoundingClientRect();
  if (box.top >= 0 && box.bottom <= window.innerHeight) return;
  panel.classList.remove('va-sheet--anchored');
  for (const name of ['--sheet-left', '--sheet-top', '--sheet-bottom']) panel.style.removeProperty(name);
}
