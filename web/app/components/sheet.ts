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
  onClose?(): void;
}

const FOCUSABLE = 'button:not([disabled]), a[href], input:not([disabled]), select:not([disabled]), [tabindex="0"]';

// Bottom sheet: the base of the Confirm, action and Explain sheets. A modal dialog on a
// full-screen scrim with a handle; focus moves in and Tab stays inside. Esc or one tap on the
// scrim closes it and focus returns to the opener. Wider than 640 px the same content opens as
// a popover anchored to the opener. Event: onClose, once, however it closed.
export function openSheet(props: SheetProps): { panel: HTMLElement; close(): void } {
  const panel = el('div', {
    class: 'va-sheet' + (props.className ? ' ' + props.className : ''),
    attrs: { role: 'dialog', 'aria-modal': 'true', 'aria-label': props.label, tabindex: '-1' },
    children: [el('span', { class: 'va-sheet__handle', attrs: { 'aria-hidden': 'true' } }), ...props.content],
  });
  const layer = el('div', { class: 'va-sheet-layer', children: [
    el('div', { class: 'va-scrim', on: { click: () => close() } }), panel,
  ] });
  let open = true;
  function close() {
    if (!open) return;
    open = false;
    document.removeEventListener('keydown', onKey, true);
    layer.remove();
    if (props.opener?.isConnected) props.opener.focus();
    props.onClose?.();
  }
  function onKey(event: KeyboardEvent) {
    if (event.key === 'Escape') {
      event.preventDefault();
      close();
    } else if (event.key === 'Tab') {
      const stops = [...panel.querySelectorAll<HTMLElement>(FOCUSABLE)];
      const at = stops.indexOf(document.activeElement as HTMLElement);
      const next = event.shiftKey ? (at <= 0 ? stops.length - 1 : at - 1) : (at === stops.length - 1 ? 0 : at + 1);
      event.preventDefault();
      (stops[next] || panel).focus();
    }
  }
  if (props.anchored !== false) anchor(panel, props.opener);
  document.addEventListener('keydown', onKey, true);
  document.body.appendChild(layer);
  unanchorIfClipped(panel);
  (props.initialFocus || panel.querySelector<HTMLElement>(FOCUSABLE) || panel).focus();
  return { panel, close };
}

// The popover opens under its opener, or over it when the opener sits low on the screen; over an
// opener inside a bar fixed to the window's foot (the transport) it clears the bar. Its left edge
// sits on the opener's, or its right edge on the opener's when the opener is in the right half.
// An opener off the screen or with no box, such as a hidden file input, leaves the bottom sheet,
// and so does a popover too tall for the room beside its opener (unanchorIfClipped).
const POPOVER_WIDTH = 360;
function anchor(panel: HTMLElement, opener: HTMLElement | null) {
  if (!opener || !window.matchMedia?.('(min-width: 640px)').matches) return;
  const box = opener.getBoundingClientRect();
  if (!box.width || !box.height || box.bottom <= 0 || box.top >= window.innerHeight) return;
  panel.classList.add('va-sheet--anchored');
  const left = box.left + box.width / 2 > window.innerWidth / 2 ? box.right - POPOVER_WIDTH : box.left;
  panel.style.setProperty('--sheet-left', Math.max(16, Math.min(left, window.innerWidth - POPOVER_WIDTH - 16)) + 'px');
  if (box.bottom < window.innerHeight * 0.6) panel.style.setProperty('--sheet-top', box.bottom + 8 + 'px');
  else panel.style.setProperty('--sheet-bottom', window.innerHeight - (barTop(opener) ?? box.top) + 8 + 'px');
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
