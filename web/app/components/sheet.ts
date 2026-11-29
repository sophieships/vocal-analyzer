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

const FOCUSABLE = 'button:not([disabled]), a[href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex="0"]';

let dismiss: (() => void) | null = null;

export function closeActiveSheet() {
  dismiss?.();
}

// Bottom sheet: the base of the Confirm, action and Explain sheets. A modal dialog on a
// full-screen scrim with a handle; focus moves in and Tab stays inside. Esc or one tap on the
// scrim closes it and focus returns to the opener. Wider than 640 px the same content opens as
// a popover anchored to the opener. Event: onClose, once, however it closed.
export function openSheet(props: SheetProps): { panel: HTMLElement; close(): void } {
  closeActiveSheet();
  const panel = el('div', {
    class: 'va-sheet' + (props.className ? ' ' + props.className : ''),
    attrs: { role: 'dialog', 'aria-modal': 'true', 'aria-label': props.label, tabindex: '-1' },
    children: [el('span', { class: 'va-sheet__handle', attrs: { 'aria-hidden': 'true' } }), ...props.content],
  });
  const layer = el('div', { class: 'va-sheet-layer', children: [
    el('div', { class: 'va-scrim', on: { click: () => close() } }), panel,
  ] });
  const body = document.body;
  const lifetime = new window.AbortController();
  const background = new Set<Element>();
  function inertBackground() {
    for (const sibling of body.children) {
      if (sibling === layer || sibling.hasAttribute('inert')) continue;
      sibling.setAttribute('inert', '');
      background.add(sibling);
    }
  }
  const observer = new window.MutationObserver(inertBackground);
  function finish(restoreFocus: boolean) {
    if (lifetime.signal.aborted) return;
    dismiss = null;
    lifetime.abort();
    observer.disconnect();
    layer.remove();
    for (const sibling of background) sibling.removeAttribute('inert');
    if (restoreFocus && props.opener?.isConnected) props.opener.focus();
    props.onClose?.();
  }
  function close() { finish(true); }
  const focusable = () => [...panel.querySelectorAll<HTMLElement>(FOCUSABLE)]
    .filter(node => !node.closest('[hidden], [inert]') && !node.matches(':disabled'));
  function onKey(event: KeyboardEvent) {
    if (event.key === 'Escape') {
      event.preventDefault();
      close();
    } else if (event.key === 'Tab') {
      const stops = focusable();
      const at = stops.indexOf(document.activeElement as HTMLElement);
      const next = event.shiftKey ? (at <= 0 ? stops.length - 1 : at - 1) : (at === stops.length - 1 ? 0 : at + 1);
      event.preventDefault();
      (stops[next] || panel).focus();
    }
  }
  dismiss = () => finish(false);
  if (props.anchored !== false) anchor(panel, props.opener, props.explains ?? props.opener);
  document.addEventListener('keydown', onKey, { capture: true, signal: lifetime.signal });
  body.appendChild(layer);
  unanchorIfClipped(panel);
  if (props.explains && !panel.classList.contains('va-sheet--anchored')) keepAbove(panel, props.explains);
  (props.initialFocus || focusable()[0] || panel).focus();
  inertBackground();
  // An asynchronous delete can add its undo bar directly to the body while the sheet is open.
  observer.observe(body, { childList: true });
  return { panel, close };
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
