import { pendingDeletes } from '../pending-deletes';
import { el } from '../shared/dom-helpers';
import { placeSheetNotice } from '../components/sheet';

/*
 * A delete from the Recordings list shows its Undo bar in the deleted row's place: between the
 * rows that were beside it, found again by id after the list re-renders.
 */

const rowId = (row: Element | null | undefined) =>
  row?.getAttribute('data-session-id') ?? row?.getAttribute('data-errored-id') ?? null;

export function libraryUndoSlot(
  list: HTMLElement,
  rows: () => ArrayLike<HTMLElement>,
  rowOf: (id: string) => HTMLElement | null
) {
  let slot: { key: string; next: string | null; previous: string | null } | null = null;
  return {
    /**
     * Keeps `sessionId`'s place for its delete's Undo bar, as pending-deletes' `inRow`, whose
     * `focusNext` focuses the row then in that place; undefined when the row isn't listed.
     */
    inRow(this: void, sessionId: string) {
      const row = rowOf(sessionId);
      if (!row) return undefined;
      const at = Array.from(rows()).indexOf(row);
      slot = {
        key: 'session:' + sessionId,
        next: rowId(row.nextElementSibling),
        previous: rowId(row.previousElementSibling),
      };
      return { focusNext: () => pendingDeletes.focusRowAt(rows(), at) };
    },
    /** Puts the Undo bar back in its place after a render; forgets the place once the bar is gone. */
    place() {
      const bar = slot && pendingDeletes.inRowBar(slot.key);
      if (!slot || !bar) {
        slot = null;
        return;
      }
      const node = el('div', {
        class: 'va-undo-slot',
        attrs: { role: 'listitem' },
        children: [bar],
      });
      const next = slot.next && rowOf(slot.next);
      const previous = slot.previous && rowOf(slot.previous);
      if (next) next.before(node);
      else if (previous) previous.after(node);
      else (list.querySelector('.va-rows') ?? list).append(node);
      placeSheetNotice(bar);
    },
    /** True while a delete's Undo bar holds a row's place. */
    holding: () => !!slot && !!pendingDeletes.inRowBar(slot.key),
    /** True from a delete keeping a place until a render finds its bar gone. */
    kept: () => slot !== null,
  };
}
