// Deferred deletes with an undo bar, shared by every surface of both builds.
//
// A delete hides its row at once and shows the undo bar. The real delete
// (ApplicationOperations' unchanged row-first delete) is sent only when the
// bar expires, or at once when the page is hidden or unloaded. Undo cancels
// it and restores the row. Nothing reaches storage until commit, so the
// server's and the browser store's delete invariants are untouched (#906).
//
// The bar is one element for the whole page; routes are hash routes in one
// document, so a pending delete survives navigation between surfaces.
import { el } from './shared/dom-helpers';
import { applicationMode } from './application/bootstrap';

export const UNDO_DELAY_MS = 8000;

export interface DeferredDelete {
  /** Namespaced ids the item hides while pending, e.g. "session:<id>". */
  keys: string[];
  kind: 'recording' | 'practice';
  /** User text; rendered with textContent. */
  label: string;
  /** Removes the row from the screen and moves focus. Runs after the bar shows. */
  hide(): void;
  /** Sends the delete. */
  commit(): Promise<void>;
  /** Puts the row back, after Undo or a failed commit. */
  restore(): void;
  committed?(): void;
  failed?(error: unknown): void;
}

export interface PendingDeletesEnv {
  window: Window;
  document: Document;
  delayMs: number;
  setTimeout(fn: () => void, ms: number): unknown;
  clearTimeout(handle: unknown): void;
  /** True when a deferred delete could not be sent, so the delete is confirmed and sent at once. */
  offline(): boolean;
  confirm(message: string): boolean;
}

export function createPendingDeletes(env: PendingDeletesEnv) {
  const doc = env.document;
  let batch: DeferredDelete[] = [];
  const committing = new Set<DeferredDelete>();
  let timer: unknown = null;
  let focusAfterBar: HTMLElement | null = null;

  const text = el('span', { class: 'undo-bar-text' });
  const undoButton = el('button', {
    class: 'btn-ghost rounded-lg px-3 h-8 text-xs undo-bar-btn',
    text: 'Undo',
    attrs: { type: 'button' },
    on: { click: () => undo() },
  });
  const bar = el('div', {
    class: 'undo-bar',
    attrs: { role: 'status', hidden: '' },
    children: [text, undoButton],
  });
  doc.body.appendChild(bar);

  function message(items: DeferredDelete[]): string {
    if (items.length === 1) return 'Deleted “' + items[0].label + '”';
    const noun = items.every(item => item.kind === 'recording') ? ' recordings' : ' items';
    return 'Deleted ' + items.length + noun;
  }

  function stopTimer() {
    if (timer !== null) env.clearTimeout(timer);
    timer = null;
  }

  // Hiding the bar must not drop keyboard focus on the page body.
  function hideBar() {
    const hadFocus = bar.contains(doc.activeElement);
    bar.setAttribute('hidden', '');
    text.textContent = '';
    if (hadFocus && focusAfterBar && focusAfterBar.isConnected) focusAfterBar.focus();
    focusAfterBar = null;
  }

  function settle(item: DeferredDelete, result: Promise<void>): Promise<void> {
    return result.then(
      () => { committing.delete(item); item.committed?.(); },
      (error: unknown) => { committing.delete(item); item.restore(); item.failed?.(error); },
    );
  }

  // Items stay hidden (isPending) until their own commit settles.
  function take(): DeferredDelete[] {
    stopTimer();
    const items = batch;
    batch = [];
    items.forEach(item => committing.add(item));
    hideBar();
    return items;
  }

  /** Sends the pending deletes one after another, as the bar expires. */
  async function expire(): Promise<void> {
    timer = null;
    for (const item of take()) await settle(item, Promise.resolve().then(() => item.commit()));
  }

  /**
   * Sends every pending delete now. Each request starts before this returns,
   * so a page being hidden or unloaded still gets them out.
   */
  function flush(): Promise<void> {
    const items = take();
    return Promise.all(items.map(item => {
      let started: Promise<void>;
      try { started = item.commit(); } catch (error) { started = Promise.reject(error); }
      return settle(item, started);
    })).then(() => undefined);
  }

  function undo() {
    stopTimer();
    const items = batch;
    batch = [];
    hideBar();
    items.forEach(item => item.restore());
  }

  /** Returns false when the person declined the offline confirm. */
  function defer(item: DeferredDelete): boolean {
    if (env.offline()) {
      if (!env.confirm('You are offline, so this delete cannot be undone. Delete “' + item.label + '” now?')) return false;
      committing.add(item);
      item.hide();
      void settle(item, item.commit());
      return true;
    }
    batch.push(item);
    text.textContent = message(batch);
    bar.removeAttribute('hidden');
    item.hide();
    const active = doc.activeElement as HTMLElement | null;
    if (active && active !== doc.body && !bar.contains(active)) focusAfterBar = active;
    stopTimer();
    timer = env.setTimeout(() => { void expire(); }, env.delayMs);
    return true;
  }

  function isPending(key: string): boolean {
    const holds = (item: DeferredDelete) => item.keys.includes(key);
    return batch.some(holds) || [...committing].some(holds);
  }

  /** Focuses the first button of the row now at `index`, or Undo when no row is left. */
  function focusRowAt(rows: ArrayLike<Element>, index: number) {
    const row = rows.length ? rows[Math.min(Math.max(index, 0), rows.length - 1)] : null;
    const target = row && row.querySelector<HTMLElement>('button, a[href]');
    (target || undoButton).focus();
  }

  env.window.addEventListener('pagehide', () => { void flush(); });
  doc.addEventListener('visibilitychange', () => {
    if (doc.visibilityState === 'hidden') void flush();
  });

  return { defer, undo, flush, isPending, focusRowAt };
}

export type PendingDeletes = ReturnType<typeof createPendingDeletes>;

export const pendingDeletes: PendingDeletes = createPendingDeletes({
  window,
  document,
  delayMs: UNDO_DELAY_MS,
  setTimeout: (fn, ms) => window.setTimeout(fn, ms),
  clearTimeout: handle => window.clearTimeout(handle as number),
  // The browser build stores locally and works offline; the server build cannot reach its server.
  offline: () => applicationMode === 'http' && window.navigator.onLine === false,
  confirm: message => window.confirm(message),
});
