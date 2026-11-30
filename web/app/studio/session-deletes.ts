import type { ApplicationOperations } from '../application/operations';
import type { PendingDeletes } from '../pending-deletes';
import { errorMessage } from '../shared/dom-helpers';

/*
 * Deleting recordings from Studio. The Recordings list asks first (the delete prompt) and then
 * sends the delete at once. A failed analysis's notice and an Empty state's Delete recording act
 * at once behind the 8 s Undo bar (pending-deletes.ts). Every delete closes the reading or the
 * comparison that shows the recording.
 * A Practice take goes with its practice record and the record's take-log rows (#1275).
 */

interface DeleteHost {
  application: Pick<
    ApplicationOperations,
    'deleteSession' | 'listPracticeRecords' | 'deletePracticeRecord'
  >;
  forgetTake(recordId: string): Promise<void>;
  pendingDeletes: PendingDeletes;
  library: {
    labelOf(id: string): string | null;
    removeLocal(id: string): void;
    refresh(): Promise<void>;
    undoInRow(id: string): { focusNext(): void } | undefined;
    rows(): ArrayLike<HTMLElement>;
    indexOf(id: string): number;
  };
  notices: { problem(title: string, caption: string): void };
  /** Whether the reading, or a comparison, shows `id`. */
  isOpen(id: string): boolean;
  /** Closes what shows `id`, if anything does. */
  deleted(id: string): void;
  openSession(id: string): void;
}

export function createSessionDeletes(host: DeleteHost) {
  const { library, pendingDeletes } = host;

  // The reading or the comparison showing the recording closes; the list drops its row.
  function hide(sessionId: string) {
    host.deleted(sessionId);
    library.removeLocal(sessionId);
  }

  // The practice record linked to each analysis, read before anything is deleted: the link is
  // the analysis's, so it is gone once the analysis is.
  const linkedRecords = () =>
    host.application
      .listPracticeRecords()
      .then(
        (list) =>
          new Map(
            list.items.flatMap((record) =>
              record.session_id ? [[record.session_id, record.id] as const] : []
            )
          )
      );

  // The record goes first, so a failed analysis delete leaves a row to try again from, never a
  // record that no list shows.
  async function remove(sessionId: string, records: Promise<Map<string, string>>) {
    const recordId = (await records).get(sessionId);
    if (recordId) {
      await host.application.deletePracticeRecord(recordId);
      await host.forgetTake(recordId);
    }
    await host.application.deleteSession(sessionId);
  }

  return {
    /**
     * The list's deletes, already confirmed: sent now, each failure its own notice and its row
     * back. Each row stays hidden through a list refresh until its own delete settles.
     */
    async now(sessionIds: string[]) {
      const records = linkedRecords();
      await Promise.all(
        sessionIds.map((id) => {
          const label = library.labelOf(id) || 'recording';
          return pendingDeletes.send({
            keys: ['session:' + id],
            hide: () => hide(id),
            commit: () => remove(id, records),
            restore() {
              void library.refresh();
            },
            failed(err) {
              console.warn('Session delete failed:', err);
              host.notices.problem("Couldn't delete " + label, errorMessage(err));
            },
          });
        })
      );
      void library.refresh();
    },
    /** A failed analysis's notice and an Empty state's Delete recording: deferred behind the undo bar, which stands in the row's place; Undo reopens the reading. */
    deferred(sessionId: string, opts?: { errored?: boolean; name?: string }) {
      const wasOpen = host.isOpen(sessionId);
      const label =
        library.labelOf(sessionId) ||
        opts?.name ||
        (opts?.errored ? 'failed analysis' : 'recording');
      pendingDeletes.defer({
        keys: ['session:' + sessionId],
        label,
        inRow: library.undoInRow(sessionId),
        hide() {
          hide(sessionId);
          pendingDeletes.focusUndo();
        },
        commit: () => remove(sessionId, linkedRecords()),
        restore() {
          void library.refresh().then(() => {
            if (wasOpen) host.openSession(sessionId);
            pendingDeletes.focusRowAt(library.rows(), library.indexOf(sessionId));
          });
        },
        committed() {
          void library.refresh();
        },
        failed(err) {
          console.warn('Session delete failed:', err);
          host.notices.problem("Couldn't delete " + label, errorMessage(err));
        },
      });
    },
  };
}
