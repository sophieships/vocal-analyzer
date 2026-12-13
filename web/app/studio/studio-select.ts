import type { SessionSummary } from '../application/generated';
import { button } from '../components/button';
import { confirmSheet } from '../components/confirm-sheet';
import { selectBar } from '../components/select-bar';
import type { FailedJob } from '../job-rows';
import * as F from '../recordings-format';
import { el } from '../shared/dom-helpers';
import { shell } from '../shell';
import { isReference } from './recording-reference';
import * as L from './studio-library-logic';

/*
 * The Recordings list's Select mode and its delete prompts (LIBRARY.md). Select swaps the
 * page header for "Select recordings" with Cancel, turns the rows into checkboxes and shows the
 * Select bar: the count, Compare with exactly two, Delete with one or more. A row's trash asks
 * with the same prompt for one recording. Cancel or Escape leaves with focus on Select.
 */

interface SelectHost {
  sessions(): SessionSummary[];
  errored(): FailedJob[];
  withTime(): ReadonlySet<string>;
  /** The analyses Practice saved, by id. */
  practice(): Record<string, boolean>;
  render(): void;
  /** Focuses the Select button, where leaving returns. */
  focusSelect(): void;
  onCompare(olderId: string, newerId: string): void;
  /** The confirmed deletes; the list has focused what follows the rows. */
  onDelete(ids: string[]): void;
}

export function createSelectMode(host: SelectHost) {
  const selected = new Set<string>();
  let mode: 'manual' | 'comparison' | null = null;
  const bar = selectBar({
    label: 'Selected recordings',
    onCompare: compare,
    onDelete: () => void askDelete([...selected], bar.remove),
  });
  const cancel = button({
    label: 'Cancel',
    kind: 'quiet',
    dense: true,
    onPress: () => leave(true),
  });
  const head = el('div', {
    class: 'va-library__head',
    children: [el('h1', { class: 'va-library__title', text: 'Select recordings' }), cancel],
  });
  sync();

  function sync() {
    head.hidden = !mode;
    bar.root.hidden = !mode;
    bar.setCount(selected.size);
    shell.setSelectBar(mode !== null);
  }

  /** Enters Select mode; the Select button goes away with the tools, so focus moves to Cancel. */
  function enter(first?: string) {
    mode = first ? 'comparison' : 'manual';
    selected.clear();
    if (first) selected.add(first);
    sync();
    host.render();
    cancel.focus();
  }

  /** Leaves Select mode; `focusSelect` for Cancel and Escape, which return to the Select button. */
  function leave(focusSelect: boolean) {
    if (!mode) return;
    mode = null;
    selected.clear();
    sync();
    host.render();
    if (focusSelect) host.focusSelect();
  }

  function toggle(id: string) {
    if (selected.has(id)) selected.delete(id);
    else selected.add(id);
    sync();
    host.render();
  }

  /** Drops selections the list no longer holds. */
  function prune(listed: (id: string) => boolean) {
    for (const id of [...selected]) if (!listed(id)) selected.delete(id);
    sync();
  }

  function compare() {
    const pair = L.comparePair([...selected], host.sessions());
    if (!pair) return;
    leave(false);
    host.onCompare(pair.aId, pair.bId);
  }

  function describe(id: string): L.Deletable {
    const session = host.sessions().find((s) => s.id === id);
    if (session)
      return {
        name: F.displayName(session),
        pieces: L.captionPieces(session, host.withTime().has(id)),
        timestamp: session.timestamp,
        practice: !!host.practice()[id],
        reference: isReference(id),
      };
    const failed = host.errored().find((e) => e.id === id);
    return {
      name: F.displayName(failed) || 'recording',
      pieces: [],
      timestamp: failed?.timestamp,
      failed: true,
    };
  }

  /** The delete prompt for `ids`; true when Delete was pressed, after which the delete is reported. */
  async function askDelete(ids: string[], opener?: HTMLElement | null) {
    if (!ids.length) return false;
    const prompt = L.deletePrompt(ids.map(describe));
    const confirmed = await confirmSheet(
      {
        ...prompt,
        confirmLabel: 'Delete',
        confirmIcon: 'trash-2',
        cancelLabel: 'Cancel',
        dialog: true,
      },
      opener
    );
    if (!confirmed) return false;
    if (mode) leave(true);
    host.onDelete(ids);
    return true;
  }

  return {
    head,
    bar: bar.root,
    selected,
    active: () => mode !== null,
    forComparison: () => mode === 'comparison',
    enter,
    leave,
    toggle,
    prune,
    askDelete,
  };
}
