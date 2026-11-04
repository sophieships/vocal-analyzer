import type {PendingDeletes} from '../pending-deletes';
import {errorMessage} from '../shared/dom-helpers';

/*
 * Deleting recordings from Studio. The Recordings list asks first (the delete prompt) and then
 * sends the delete at once; the reading's own Delete acts at once behind the 8 s Undo bar
 * (pending-deletes.ts). Both close the reading or the comparison that shows the recording.
 */

interface DeleteHost {
  application: {deleteSession(id: string): Promise<unknown>};
  pendingDeletes: PendingDeletes;
  library: {
    labelOf(id: string): string | null;
    removeLocal(id: string): void;
    refresh(): Promise<void>;
    undoInRow(id: string): {focusNext(): void} | undefined;
    rows(): ArrayLike<HTMLElement>;
    indexOf(id: string): number;
  };
  notices: {problem(title: string, caption: string): void};
  isOpen(id: string): boolean;
  closeSession(): void;
  openSession(id: string): void;
  compareInvolves(id: string): boolean;
  exitCompare(): void;
}

export function createSessionDeletes(host: DeleteHost) {
  const {library, pendingDeletes} = host;

  // The reading or the comparison showing the recording closes; the list drops its row.
  function hide(sessionId: string) {
    if (host.isOpen(sessionId)) host.closeSession();
    if (host.compareInvolves(sessionId)) {
      host.exitCompare();
      host.closeSession();
    }
    library.removeLocal(sessionId);
  }

  return {
    /** The list's deletes, already confirmed: sent now, each failure its own notice, then the list reloads. */
    async now(sessionIds: string[]) {
      const labels = sessionIds.map(id => library.labelOf(id) || 'recording');
      sessionIds.forEach(hide);
      const results = await Promise.allSettled(sessionIds.map(id => host.application.deleteSession(id)));
      results.forEach((result, at) => {
        if (result.status === 'rejected') {
          console.warn('Session delete failed:', result.reason);
          host.notices.problem('Couldn\'t delete ' + labels[at], errorMessage(result.reason));
        }
      });
      void library.refresh();
    },
    /** The reading's delete: deferred behind the undo bar, which stands in the row's place; Undo reopens the reading. */
    deferred(sessionId: string, opts?: {errored?: boolean; name?: string}) {
      const wasOpen = host.isOpen(sessionId);
      const label = library.labelOf(sessionId) || opts?.name || (opts?.errored ? 'failed analysis' : 'recording');
      pendingDeletes.defer({
        keys: ['session:' + sessionId],
        label,
        inRow: library.undoInRow(sessionId),
        hide() {
          hide(sessionId);
          pendingDeletes.focusUndo();
        },
        commit: () => host.application.deleteSession(sessionId).then(() => undefined),
        restore() {
          void library.refresh().then(() => {
            if (wasOpen) host.openSession(sessionId);
            pendingDeletes.focusRowAt(library.rows(), library.indexOf(sessionId));
          });
        },
        committed() { void library.refresh(); },
        failed(err) {
          console.warn('Session delete failed:', err);
          host.notices.problem('Couldn\'t delete ' + label, errorMessage(err));
        },
      });
    },
  };
}
