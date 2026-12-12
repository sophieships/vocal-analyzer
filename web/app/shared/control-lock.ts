type LockableControl = HTMLButtonElement | HTMLInputElement;

const locks = new WeakMap<LockableControl, AbortController>();

function blockPress(event: Event) {
  event.preventDefault();
  event.stopImmediatePropagation();
}

/** Keeps a control in the focus order while blocking pointer and keyboard-generated clicks. */
export function setControlLocked(control: LockableControl, locked: boolean) {
  const lock = locks.get(control);
  if (locked === Boolean(lock)) return;
  if (lock) {
    lock.abort();
    locks.delete(control);
    control.removeAttribute('aria-disabled');
  } else {
    const controller = new control.ownerDocument.defaultView!.AbortController();
    control.addEventListener('click', blockPress, { capture: true, signal: controller.signal });
    locks.set(control, controller);
    control.setAttribute('aria-disabled', 'true');
  }
}
