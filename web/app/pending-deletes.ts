// Deferred deletes with an undo bar, shared by every surface of both builds.
//
// A delete hides its row at once and shows the undo bar. The real delete
// (ApplicationOperations' unchanged row-first delete) is sent only when the
// bar expires, at once when the page is hidden or unloaded or the route
// changes, or when a second delete takes the bar. Undo cancels it and restores
// the row. Nothing reaches storage until commit, so the server's and the
// browser store's delete invariants are untouched (#906). A backup restore
// (settings-device.ts) is the one change written before its bar shows: its
// commit does nothing, and Undo calls the restore's undo.
//
// The bar is one element for the whole page; routes are hash routes in one
// document. It floats at the foot of the page, or, for a list that asks for it
// (`inRow`), stands in the deleted row's place. Its timer pauses while the bar
// has focus or the pointer. Whether a delete can be sent at all is the row's
// question (list-rows.ts deletesReachable): an unreachable server disables it.
import { undoBar } from './components/undo-bar';
import { placeSheetNotice } from './components/sheet';

const UNDO_DELAY_MS = 8000;

interface DeferredDelete {
  /** Namespaced ids the item hides while pending, e.g. "session:<id>". */
  keys: string[];
  /** User text naming what goes, e.g. "reading-week-3.wav" or "4 takes from today"; rendered with textContent. */
  label: string;
  /**
   * The bar's text for an undoable change that is not a delete, such as a band reset ("Reset
   * your pitch band; it was 150–255 Hz"). A commit that fails restores it.
   */
  undoMessage?: string;
  /**
   * Set by a list that draws the bar in the deleted row's place (`inRowBar`). `focusNext` moves
   * focus to the row after it when the bar closes with focus in it and the delete is sent.
   */
  inRow?: { focusNext(): void };
  /** Removes the row from the screen and moves focus. Runs after the bar shows. */
  hide(): void;
  /** Sends the delete. */
  commit(): Promise<void>;
  /** Puts the row back, after Undo or a failed commit. */
  restore(): void;
  committed?(): void;
  /** Runs after restore() when the person pressed Undo. */
  undone?(): void;
  failed?(error: unknown): void;
}

interface PendingDeletesEnv {
  window: Window;
  document: Document;
  delayMs: number;
  setTimeout(fn: () => void, ms: number): unknown;
  clearTimeout(handle: unknown): void;
  now(): number;
}

const routeOf = (hash: string) => hash.replace(/^#/, '').split('/')[0];

export function createPendingDeletes(env: PendingDeletesEnv) {
  const doc = env.document;
  let pending: DeferredDelete | null = null;
  const committing = new Set<DeferredDelete>();
  let timer: unknown = null;
  let deadline = 0;
  // The time left while the bar is held; null while the timer runs.
  let heldRemaining: number | null = null;
  let focusAfterBar: HTMLElement | null = null;
  let route = routeOf(env.window.location.hash);

  const bar = undoBar({ onUndo: () => undo(), onHold: (held) => hold(held) });
  doc.body.appendChild(bar.root);

  function stopTimer() {
    if (timer !== null) env.clearTimeout(timer);
    timer = null;
    heldRemaining = null;
  }

  function startTimer(ms: number) {
    deadline = env.now() + ms;
    timer = env.setTimeout(() => {
      void expire();
    }, ms);
  }

  function hold(held: boolean) {
    if (held && timer !== null) {
      const left = Math.max(0, deadline - env.now());
      stopTimer();
      heldRemaining = left;
    } else if (!held && heldRemaining !== null) {
      const left = heldRemaining;
      heldRemaining = null;
      startTimer(left);
    }
  }

  // Hiding the bar must not drop keyboard focus on the page body. An in-row bar's sent delete
  // moves focus to the next row; its undone delete leaves focus to restore(), on the row.
  function hideBar(item: DeferredDelete | null, undone: boolean) {
    const hadFocus = bar.root.contains(doc.activeElement);
    bar.hide();
    if (hadFocus && item?.inRow) {
      if (!undone) item.inRow.focusNext();
    } else if (hadFocus && focusAfterBar && focusAfterBar.isConnected) focusAfterBar.focus();
    focusAfterBar = null;
  }

  function settle(item: DeferredDelete, result: Promise<void>): Promise<void> {
    return result.then(
      () => {
        committing.delete(item);
        item.committed?.();
      },
      (error: unknown) => {
        committing.delete(item);
        item.restore();
        item.failed?.(error);
      }
    );
  }

  // The item stays hidden (isPending) until its own commit settles.
  function take(): DeferredDelete | null {
    stopTimer();
    const item = pending;
    pending = null;
    if (item) committing.add(item);
    hideBar(item, false);
    return item;
  }

  /** Sends the pending delete as the bar expires. */
  async function expire(): Promise<void> {
    timer = null;
    const item = take();
    if (item)
      await settle(
        item,
        Promise.resolve().then(() => item.commit())
      );
  }

  /**
   * Sends the pending delete now. The request starts before this returns, so a
   * page being hidden or unloaded still gets it out.
   */
  function flush(): Promise<void> {
    const item = take();
    if (!item) return Promise.resolve();
    let started: Promise<void>;
    try {
      started = item.commit();
    } catch (error) {
      started = Promise.reject(error);
    }
    return settle(item, started);
  }

  function undo() {
    stopTimer();
    const item = pending;
    pending = null;
    hideBar(item, true);
    item?.restore();
    item?.undone?.();
  }

  /** One bar at a time: a second delete sends the first. */
  function defer(item: DeferredDelete): void {
    void flush();
    pending = item;
    bar.root.classList.toggle('va-undo--row', !!item.inRow);
    if (!item.inRow && bar.root.parentNode !== doc.body) doc.body.appendChild(bar.root);
    bar.show(item.undoMessage ?? 'Deleted ' + item.label);
    if (!item.inRow) placeSheetNotice(bar.root);
    item.hide();
    const active = doc.activeElement as HTMLElement | null;
    if (active && active !== doc.body && !bar.root.contains(active)) focusAfterBar = active;
    if (bar.isHeld()) heldRemaining = env.delayMs;
    else startTimer(env.delayMs);
  }

  /**
   * Sends a delete the person already confirmed, with no undo bar. Its keys stay pending, so a
   * list refresh keeps the row hidden, until the delete settles; a failed one restores the row.
   */
  function send(item: Omit<DeferredDelete, 'label' | 'undoMessage' | 'inRow'>): Promise<void> {
    const sent: DeferredDelete = { ...item, label: '' };
    committing.add(sent);
    sent.hide();
    let started: Promise<void>;
    try {
      started = sent.commit();
    } catch (error) {
      started = Promise.reject(error);
    }
    return settle(sent, started);
  }

  function isPending(key: string): boolean {
    const holds = (item: DeferredDelete) => item.keys.includes(key);
    return (pending !== null && holds(pending)) || [...committing].some(holds);
  }

  /** The bar, while it holds `key`'s delete for a list that draws it in the row's place; else null. */
  function inRowBar(key: string): HTMLElement | null {
    return pending?.inRow && pending.keys.includes(key) ? bar.root : null;
  }

  /** Focuses the first button of the row now at `index`, or Undo when no row is left. */
  function focusRowAt(rows: ArrayLike<Element>, index: number) {
    const row = rows.length ? rows[Math.min(Math.max(index, 0), rows.length - 1)] : null;
    const target = row && row.querySelector<HTMLElement>('button, a[href]');
    if (target) target.focus();
    else bar.focusUndo();
  }

  env.window.addEventListener('pagehide', () => {
    void flush();
  });
  doc.addEventListener('visibilitychange', () => {
    if (doc.visibilityState === 'hidden') void flush();
  });
  // Leaving the screen sends the delete; a sub-route of the same screen does not.
  env.window.addEventListener('hashchange', () => {
    const next = routeOf(env.window.location.hash);
    if (next !== route) void flush();
    route = next;
  });

  return {
    defer,
    send,
    undo,
    flush,
    isPending,
    inRowBar,
    focusRowAt,
    focusUndo: () => bar.focusUndo(),
  };
}

export type PendingDeletes = ReturnType<typeof createPendingDeletes>;

export const pendingDeletes: PendingDeletes = createPendingDeletes({
  window,
  document,
  delayMs: UNDO_DELAY_MS,
  setTimeout: (fn, ms) => window.setTimeout(fn, ms),
  clearTimeout: (handle) => window.clearTimeout(handle as number),
  now: () => Date.now(),
});
