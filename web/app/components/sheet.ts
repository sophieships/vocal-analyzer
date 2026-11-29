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

interface OpenSheet {
  panel: HTMLDialogElement;
  route: string;
  noticeSlot: HTMLElement;
  notices: Map<HTMLElement, Comment>;
  fit(): void;
  settle(restoreFocus: boolean): void;
}

const sheets = new Map<HTMLDialogElement, OpenSheet>();

function topSheet(doc: Document): OpenSheet | undefined {
  return [...sheets.values()].reverse().find(({ panel }) => panel.ownerDocument === doc && panel.isConnected && panel.open);
}

export function hasOpenSheet(): boolean {
  return !!topSheet(document);
}

export function closeSheetsForNavigation(destination: string | null = window.location.hash): boolean {
  const closing = [...sheets.values()].filter(({ panel, route }) =>
    panel.ownerDocument === document && route !== destination);
  for (const sheet of closing.reverse()) sheet.settle(false);
  return closing.length > 0;
}

function moveNotice(sheet: OpenSheet, node: HTMLElement, position: Comment) {
  if (!sheet.noticeSlot.parentElement) sheet.panel.firstElementChild!.after(sheet.noticeSlot);
  sheet.notices.set(node, position);
  sheet.noticeSlot.append(node);
  sheet.fit();
}

/** Places a page notice at its accessible destination and returns that host. */
export function placeSheetNotice(node: HTMLElement): HTMLElement | null {
  const page = node.parentElement;
  const sheet = topSheet(node.ownerDocument);
  if (!page || !sheet || sheet.panel.contains(node)) return page;
  // A comment keeps the original position even in a list that inserts notices by priority.
  const position = node.ownerDocument.createComment('');
  node.before(position);
  sheet.notices.get(node)?.remove();
  moveNotice(sheet, node, position);
  return sheet.noticeSlot;
}

const TAB_STOPS = 'a[href], button, input, select, textarea, summary, audio[controls], video[controls], [contenteditable], [tabindex]';

function tabWithin(panel: HTMLDialogElement, event: KeyboardEvent) {
  if (event.key !== 'Tab' || event.defaultPrevented || event.altKey || event.ctrlKey || event.metaKey) return;
  // Native containment can cycle through browser chrome, and WebKit can skip buttons on Tab.
  const stops = [...panel.querySelectorAll<HTMLElement>(TAB_STOPS)]
    .filter(node => node.tabIndex >= 0 && !node.matches(':disabled') && !node.closest('[inert]')
      && node.getClientRects().length > 0 && getComputedStyle(node).visibility === 'visible')
    .sort((a, b) => (a.tabIndex || Number.MAX_SAFE_INTEGER) - (b.tabIndex || Number.MAX_SAFE_INTEGER));
  event.preventDefault();
  if (!stops.length) return;
  const current = stops.indexOf(panel.ownerDocument.activeElement as HTMLElement);
  const next = event.shiftKey ? (current <= 0 ? stops.length - 1 : current - 1) : (current + 1) % stops.length;
  stops[next].focus();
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
  const doc = panel.ownerDocument;
  const route = doc.location?.hash ?? '';
  const noticeSlot = el('div', { class: 'va-sheet__notices' });
  const notices = new Map<HTMLElement, Comment>();
  const position = props.anchored === false ? null : anchor(panel, props.opener, props.explains ?? props.opener);
  const fit = () => unanchorIfClipped(panel, position);
  const observer = new window.MutationObserver(() => {
    if (!panel.isConnected) {
      settle(true);
      return;
    }
    for (const [node, marker] of notices) {
      if (node.parentNode === noticeSlot) continue;
      marker.remove();
      notices.delete(node);
    }
  });

  function settle(restoreFocus: boolean) {
    if (!sheets.delete(panel)) return;
    lifetime.abort();
    observer.disconnect();
    const restore = restoreFocus && route === doc.location?.hash;
    const underlying = restore ? topSheet(doc) : undefined;
    for (const [node, marker] of notices) {
      if (node.parentNode === noticeSlot && marker.isConnected) {
        if (underlying) { moveNotice(underlying, node, marker); continue; }
        marker.replaceWith(node);
      }
      marker.remove();
    }
    // Removing the modal first on navigation bypasses the browser's previous-focus restoration.
    if (!restore) panel.remove();
    panel.close();
    panel.remove();
    if (restore && props.opener?.isConnected && !props.opener.closest('[hidden], .hidden')) props.opener.focus();
    props.onClose?.();
  }
  panel.addEventListener('close', () => settle(true), { signal });
  panel.addEventListener('cancel', event => {
    event.preventDefault();
    settle(true);
  }, { signal });
  panel.addEventListener('keydown', event => tabWithin(panel, event), { signal });

  // Backdrop events target the dialog itself, as do presses in its padding.
  function outsidePanel(event: MouseEvent) {
    if (event.target !== panel) return false;
    const { left, right, top, bottom } = panel.getBoundingClientRect();
    return event.clientX < left || event.clientX >= right || event.clientY < top || event.clientY >= bottom;
  }
  let startedOutside = false;
  panel.addEventListener('pointerdown', event => { startedOutside = outsidePanel(event); }, { signal });
  panel.addEventListener('click', event => {
    if (startedOutside && outsidePanel(event)) settle(true);
  }, { signal });

  if (props.initialFocus) props.initialFocus.autofocus = true;
  const previous = topSheet(document);
  const sheet = { panel, route, noticeSlot, notices, fit, settle };
  document.body.appendChild(panel);
  sheets.set(panel, sheet);
  observer.observe(document.body, { childList: true });
  observer.observe(document.documentElement, { childList: true });
  observer.observe(noticeSlot, { childList: true });
  panel.showModal();
  if (previous) for (const [node, marker] of previous.notices) {
    if (node.parentNode !== previous.noticeSlot) continue;
    previous.notices.delete(node);
    moveNotice(sheet, node, marker);
  }
  fit();
  if (props.explains && !panel.classList.contains('va-sheet--anchored')) keepAbove(panel, props.explains);
  return { panel, close: () => settle(true) };
}

// The popover opens under what it explains (the opener, or the row given as `explains`), or over
// it when that sits low on the screen; over an opener inside a bar fixed to the window's foot (the
// transport) it clears the bar. Its left edge sits on the opener's, or its right edge on the
// opener's when the opener is in the right half. An opener off the screen or with no box, such as
// a hidden file input, leaves the bottom sheet, and so does a popover too tall for the room above
// or under what it explains (unanchorIfClipped).
const POPOVER_WIDTH = 360;
interface AnchorPosition { top: number; bottom: number }
function anchor(panel: HTMLElement, opener: HTMLElement | null, around: HTMLElement | null) {
  if (!opener || !around || !window.matchMedia?.('(min-width: 640px)').matches) return null;
  const box = opener.getBoundingClientRect();
  if (!box.width || !box.height || box.bottom <= 0 || box.top >= window.innerHeight) return null;
  const clear = around.getBoundingClientRect();
  panel.classList.add('va-sheet--anchored');
  // From the opener toward the page's end, staying in the opener's column; back from it when the window ends first.
  const left = box.left + POPOVER_WIDTH + 16 > window.innerWidth ? box.right - POPOVER_WIDTH : box.left;
  panel.style.setProperty('--sheet-left', Math.max(16, Math.min(left, window.innerWidth - POPOVER_WIDTH - 16)) + 'px');
  const position = { top: clear.bottom + 8, bottom: window.innerHeight - (barTop(opener) ?? clear.top) + 8 };
  const side = clear.bottom < window.innerHeight * 0.6 ? 'top' : 'bottom';
  panel.style.setProperty('--sheet-' + side, position[side] + 'px');
  return position;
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

function unanchorIfClipped(panel: HTMLElement, position: AnchorPosition | null) {
  if (!position || !panel.classList.contains('va-sheet--anchored')) return;
  const box = panel.getBoundingClientRect();
  if (box.top >= 0 && box.bottom <= window.innerHeight && panel.scrollHeight <= panel.clientHeight) return;
  const side = panel.style.getPropertyValue('--sheet-top') ? 'bottom' : 'top';
  const available = window.innerHeight - position[side];
  if (position[side] >= 0 && Math.max(box.height, panel.scrollHeight) <= available) {
    panel.style.removeProperty(side === 'top' ? '--sheet-bottom' : '--sheet-top');
    panel.style.setProperty('--sheet-' + side, position[side] + 'px');
    return;
  }
  panel.classList.remove('va-sheet--anchored');
  for (const name of ['--sheet-left', '--sheet-top', '--sheet-bottom']) panel.style.removeProperty(name);
}
