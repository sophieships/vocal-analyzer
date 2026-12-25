import { device } from '../application/bootstrap';
import { SAMPLE_ID } from '../adapters/sample-recording';
import { whereAudioGoes } from '../audio-privacy';
import type { Contracts } from '../application/contracts';
import type { SessionSummary } from '../application/generated';
import { button } from '../components/button';
import { emptyState } from '../components/empty-state';
import { icon } from '../components/icons';
import { notice } from '../components/notice';
import { focusBeforeNoticeRemoval, placeSheetNotice } from '../components/sheet';
import { searchField } from '../components/search-field';
import { segmented } from '../components/segmented';
import { skeleton } from '../components/skeleton';
import type * as J from '../job-rows';
import { pendingDeletes } from '../pending-deletes';
import * as F from '../recordings-format';
import { el } from '../shared/dom-helpers';
import { uploadQueue } from '../upload-queue';
import { batchNotice, showErrored } from '../list-notices';
import { patchJobRow, setFailedRowLocked, type RowContext } from '../list-rows';
import { hasLibraryRows, librarySections, noMatchingRecordings } from './library-sections';
import { adoptActiveJobs, listAll, practiceIds } from './library-data';
import { libraryUndoSlot } from './library-undo-slot';
import { parseRoute } from './routes';
import * as L from './studio-library-logic';
import { createSelectMode } from './studio-select';
import { recordingReferences, referenceGoal } from './recording-reference';

/*
 * The Recordings library at #recordings (LIBRARY.md): title and Add recording, the
 * search with Select, the All / Recordings / Practice filter, and the rows under week headings
 * with every row state; Select mode and the delete prompts are studio-select.ts. It reports
 * opening, deleting, retrying, cancelling and comparing to app.ts, which owns the reading at
 * #recordings/<id>.
 */

export interface LibraryCallbacks {
  onSelect?: (id: string) => void;
  /** Opens the latest recording in place of #recordings, without a history entry. */
  onOpenLatest?: (id: string) => void;
  onDelete?: (ids: string[]) => void;
  onCompare?: (a: string, b: string) => void;
  onReference?: (id: string | null) => void;
  onProblem?: (title: string, detail: string) => void;
  onReanalyze?: (id: string) => void;
  onRetry?: (id: string) => void;
  onRetryBatch?: (jobs: J.FailedJob[]) => void;
  onUpload?: () => void;
  /** Cancels a running analysis; only the browser build can. */
  onCancel?: (id: string) => void;
}
type ErroredSession = J.FailedJob;
type SessionList = Contracts['SessionList'];

const host = document.getElementById('studio-library');

const state = {
  sessions: [] as SessionSummary[],
  errored: [] as ErroredSession[],
  practice: {} as Record<string, boolean>,
  targets: {} as NonNullable<SessionList['targets']>,
  nearMargins: {} as NonNullable<SessionList['near_margins']>,
  // Job id -> true while its retry or delete is in flight, so a double press cannot send twice.
  busy: {} as Record<string, boolean>,
  loaded: false,
  failed: false,
  query: '',
  filter: 'all' as L.LibraryFilter,
  // Recordings whose caption carries the time of day, because another shares their day.
  withTime: new Set<string>() as ReadonlySet<string>,
  // A failure from this page whose row was out of view when it failed.
  offscreen: null as { id: string; name: string } | null,
  callbacks: {} as LibraryCallbacks,
};

// The controls above the list are built once, so typing in the search keeps focus and the
// filter keeps its pressed segment while the list re-renders below them.
const search = searchField({
  label: 'Search recordings',
  placeholder: 'Search names or dates',
  onInput(value) {
    state.query = value;
    renderList();
  },
});
const filter = segmented<L.LibraryFilter>({
  label: 'Show',
  value: 'all',
  onChange(value) {
    state.filter = value;
    renderList();
  },
  options: [
    { value: 'all', label: 'All' },
    { value: 'recordings', label: 'Recordings' },
    { value: 'practice', label: 'Practice' },
  ],
});
const selectButton = button({ label: 'Select', kind: 'secondary', onPress: () => select.enter() });
const add = button({
  label: 'Add recording',
  kind: 'primary',
  dense: true,
  onPress: () => state.callbacks.onUpload?.(),
});
add.prepend(icon('upload'));
const head = el('div', {
  class: 'va-library__head',
  children: [
    el('h1', {
      class: 'va-library__title',
      attrs: { id: 'studio-library-title' },
      text: 'Recordings',
    }),
    add,
  ],
});
const tools = el('div', {
  class: 'va-library__tools',
  children: [
    el('div', { class: 'va-library__search', children: [search.root, selectButton] }),
    filter,
  ],
});
const notices = el('div', { class: 'va-library__notices' });
const list = el('div', { class: 'va-library__list' });
const references = recordingReferences({
  changed(id) {
    markShown();
    state.callbacks.onReference?.(id);
  },
  problem: (title, detail) => state.callbacks.onProblem?.(title, detail),
});
const select = createSelectMode({
  sessions: () => state.sessions,
  errored: () => state.errored,
  withTime: () => state.withTime,
  practice: () => state.practice,
  render: () => render(),
  focusSelect() {
    selectButton.focus();
    openLatest();
  },
  onCompare: (a, b) => state.callbacks.onCompare?.(a, b),
  onDelete: (ids) => state.callbacks.onDelete?.(ids),
});
let noticeKey = '';
const undoSlot = libraryUndoSlot(list, rows, rowOf);

if (host) {
  host.append(head, select.head, tools, notices, list, select.bar);
  host.addEventListener('keydown', (event) => {
    if (event.key === 'Escape') select.leave(true);
  });
}

function rowContext(): RowContext {
  const { onSelect, onRetry, onCancel, onReanalyze } = state.callbacks;
  return {
    selecting: select.active(),
    selected: select.selected,
    referenceMenu: references.menu,
    withTime: state.withTime,
    targets: state.targets,
    nearMargins: state.nearMargins,
    busy: state.busy,
    onSelect,
    onRetry,
    onCancel,
    onReanalyze,
    onToggle: (id) => {
      select.toggle(id);
      rowOf(id)?.querySelector<HTMLElement>('.va-row__main')?.focus();
    },
    onDelete: (id, { opener }) => {
      const at = indexOf(id);
      void select.askDelete([id], opener).then((deleted) => {
        if (deleted) focusAfterDelete(at);
      });
    },
  };
}

// After a row's own delete: the row now in its place, the Empty state's Upload when none is left.
function focusAfterDelete(at: number) {
  const left = rows();
  const row = left.length ? left[Math.min(at, left.length - 1)] : null;
  (
    row?.querySelector<HTMLElement>('button') ??
    list.querySelector<HTMLElement>('.va-empty button') ??
    selectButton
  ).focus();
}

const wideEnough = () => !!window.matchMedia?.('(min-width: 1024px)').matches;
const nothingOpen = () => {
  const r = parseRoute();
  return state.loaded && r.route === 'recordings' && !r.arg && wideEnough();
};

// From 1024 px a list with nothing open opens its latest recording (LIBRARY.md); the URL is
// replaced, so Back never lands on the empty state.
function openLatest() {
  const id = !select.active() && nothingOpen() ? L.latestId(state.sessions) : null;
  if (id) state.callbacks.onOpenLatest?.(id);
}

// Notices only for news no visible row carries: the list failing to load, a failure scrolled
// out of view, a finished batch. The slot is rebuilt only when that set changes, so each notice
// is announced once.
function renderNotices() {
  if (!host) return;
  const batch = uploadQueue.finishedBatch();
  const loadFailed = state.failed && !hasLibraryRows(state);
  const key = [loadFailed ? 'failed' : '', state.offscreen?.id ?? '', batch ? batch.id : ''].join(
    '|'
  );
  if (key === noticeKey) return;
  noticeKey = key;
  const offscreen = state.offscreen;
  focusBeforeNoticeRemoval(notices);
  notices.replaceChildren(
    ...[
      loadFailed
        ? notice({
            kind: 'error',
            title: "The library didn't load",
            caption: 'Your recordings are still saved.',
            actions: [
              {
                label: 'Try again',
                onPress: () => {
                  void refresh();
                },
              },
            ],
          })
        : null,
      offscreen
        ? notice({
            kind: 'error',
            title: "Couldn't finish " + offscreen.name,
            actions: [
              {
                label: 'Show it',
                onPress: () => {
                  state.offscreen = null;
                  renderNotices();
                  showErrored(host, offscreen.id);
                },
              },
              {
                label: 'Dismiss',
                kind: 'quiet',
                onPress: () => {
                  state.offscreen = null;
                  renderNotices();
                },
              },
            ],
          })
        : null,
      batchNotice(host, state.callbacks.onRetryBatch),
    ].filter((node): node is HTMLElement => node !== null)
  );
  if (notices.childElementCount) placeSheetNotice(notices);
}

function renderList() {
  renderRows();
  undoSlot.place();
}

// The body under the controls: Skeleton rows while the first load runs, the error notice alone
// when it failed, the Empty state with the one Upload action, no matches, or the week groups.
function renderRows() {
  if (!host) return;
  const any = hasLibraryRows(state);
  // While a delete's Undo bar holds the last row's place, the list stays and the Empty state waits.
  const undoing = undoSlot.holding();
  const selecting = select.active();
  head.hidden = selecting;
  add.hidden = state.loaded && !any && !undoing;
  tools.hidden = !any || selecting;
  if (!state.loaded) {
    list.replaceChildren(
      ...(state.failed
        ? []
        : [skeleton({ shapes: ['row', 'row', 'row'], label: 'Loading your recordings' })])
    );
    return;
  }
  if (!any && undoing) {
    list.replaceChildren(el('div', { class: 'va-rows', attrs: { role: 'list' } }));
    return;
  }
  if (!any) {
    list.replaceChildren(
      emptyState({
        title: 'No recordings yet',
        body: 'Add a recording to see its pitch, resonance and expressiveness against your bands.',
        action: { label: 'Add recording', onPress: () => state.callbacks.onUpload?.() },
        note: whereAudioGoes('files'),
        alternative: {
          label: 'Open sample recording',
          onPress: () => state.callbacks.onSelect?.(SAMPLE_ID),
        },
      })
    );
    return;
  }
  const sections = librarySections(
    select.forComparison() ? { ...state, query: '', filter: 'all' } : state,
    rowContext()
  );
  if (!sections.length) {
    list.replaceChildren(
      noMatchingRecordings(state, () => {
        search.clear();
        search.input.focus();
      })
    );
    return;
  }
  list.replaceChildren(...sections);
  markShown();
}

// The recording the reading shows, whose row is marked; null on the library page.
let openRow: string | null = null;

// Beside a reading (the desktop rail), the open recording's row is marked current. app.ts calls
// this whenever the reading changes.
function markOpen(open: string | null) {
  openRow = open;
  markShown();
}

function markShown() {
  const open = openRow;
  for (const row of rows()) {
    const main = row.querySelector('.va-row__main');
    // A Practice take still analyzing opens its panel from its job row.
    const session = row.getAttribute('data-session-id');
    if (session) references.mark(row, session);
    const id = session ?? row.getAttribute('data-job-id');
    if (open !== null && id === open) main?.setAttribute('aria-current', 'page');
    else main?.removeAttribute('aria-current');
  }
}
window.addEventListener('hashchange', () => {
  if (parseRoute().route !== 'recordings') select.leave(false);
  else openLatest();
});

function render() {
  renderNotices();
  renderList();
}
// The rows' trash reads the connection when built (list-rows.ts), so the list follows it.
for (const change of ['online', 'offline'] as const)
  window.addEventListener(change, () => {
    if (state.loaded) renderList();
  });

// Overlapping refreshes (a save in this tab, a change in another tab, a return to Studio) can
// answer out of order, so only the latest call's answer is applied.
let refreshes = 0;
let ready = Promise.resolve();

function refresh() {
  const call = ++refreshes;
  ready = Promise.all([listAll(), practiceIds(), referenceGoal()]).then(
    ([data, practice, goal]) => {
      if (call !== refreshes) return;
      references.refresh(goal, data.items);
      // Rows behind the undo bar stay hidden until their delete is sent.
      const shown = (item: { id: string }) => !pendingDeletes.isPending('session:' + item.id);
      const next = {
        sessions: (data.items || []).filter(shown),
        // eslint-disable-next-line no-restricted-syntax -- API payload narrows errored rows to ErroredSession
        errored: ((data.errored || []) as unknown as ErroredSession[]).filter(shown),
        practice: practice ?? state.practice,
        targets: data.targets || {},
        nearMargins: data.near_margins || {},
      };
      // A reload that finds the same list (a return to Studio, a change elsewhere in the store)
      // leaves the rows, and the focus and scroll in them, in place.
      const unchanged =
        state.loaded &&
        !state.failed &&
        JSON.stringify(next) ===
          JSON.stringify({
            sessions: state.sessions,
            errored: state.errored,
            practice: state.practice,
            targets: state.targets,
            nearMargins: state.nearMargins,
          });
      Object.assign(state, next, {
        loaded: true,
        failed: false,
        withTime: L.sharedDays(next.sessions),
      });
      select.prune((id) => state.sessions.some((s) => s.id === id));
      if (!unchanged) render();
      else if (undoSlot.kept() && !hasLibraryRows(state)) settleLastDelete();
      openLatest();
    },
    (error) => {
      if (call !== refreshes) return;
      // A loaded list stays on screen untouched, with the focus in it; with nothing loaded the
      // error notice shows with Try again.
      console.warn('Studio library refresh failed; keeping the current list.', error);
      state.failed = true;
      if (!state.loaded || !hasLibraryRows(state)) render();
    }
  );
  return ready;
}

// The last row's delete was sent: the Empty state takes the list's place, and focus, which was
// on the closed bar, moves to its Upload action.
function settleLastDelete() {
  const hadFocus =
    document.activeElement === document.body || list.contains(document.activeElement);
  renderList();
  if (hadFocus) list.querySelector<HTMLElement>('.va-empty button')?.focus();
}

// Drops a session or failure the delete just hid, so its row leaves at once; the reconciling
// refresh agrees. A no-op if the id is not listed here.
function removeLocal(sessionId: string) {
  delete state.busy[sessionId];
  const before = state.sessions.length + state.errored.length;
  state.sessions = state.sessions.filter((s) => s.id !== sessionId);
  state.errored = state.errored.filter((e) => e.id !== sessionId);
  select.prune((id) => id !== sessionId);
  if (state.sessions.length + state.errored.length !== before) {
    render();
    openLatest();
  }
}

// Drops a failed row the person just retried; true when it left.
function removeErrored(jobId: string) {
  delete state.busy[jobId];
  const before = state.errored.length;
  state.errored = state.errored.filter((e) => e.id !== jobId);
  if (state.errored.length === before) return false;
  render();
  return true;
}

function setErroredBusy(jobId: string, busy: boolean) {
  if (busy) state.busy[jobId] = true;
  else delete state.busy[jobId];
  const row = rowOf(jobId);
  if (row?.hasAttribute('data-errored-id')) setFailedRowLocked(row, busy);
}

function rows() {
  return list.querySelectorAll<HTMLElement>('.va-row');
}

function rowOf(id: string) {
  return (
    [...rows()].find((row) =>
      [
        row.getAttribute('data-session-id'),
        row.getAttribute('data-errored-id'),
        row.getAttribute('data-job-id'),
      ].includes(id)
    ) ?? null
  );
}

/** Focuses a recording's row, for returning to the library from its reading. */
function focusRow(sessionId: string, options?: FocusOptions) {
  rowOf(sessionId)?.querySelector<HTMLElement>('.va-row__main')?.focus(options);
}

function indexOf(sessionId: string) {
  const found = rowOf(sessionId);
  return found ? [...rows()].indexOf(found) : -1;
}

function labelOf(sessionId: string) {
  const session = state.sessions.find((s) => s.id === sessionId);
  if (session) return F.displayName(session);
  const failed = state.errored.find((e) => e.id === sessionId);
  return failed ? F.displayName(failed) || null : null;
}

/** The file a download saves as: the stored file name, which keeps its extension. */
function fileOf(sessionId: string) {
  const session = state.sessions.find((s) => s.id === sessionId);
  return session ? session.filename || session.label || null : null;
}
// A failure that lands while its row is out of view gets a Notice that leads to it; one in a
// batch is reported by the batch's summary.
function noteFailure(id: string, name: string) {
  const row = rowOf(id);
  if (!row || uploadQueue.inBatch(id) || parseRoute().route !== 'recordings') return;
  const box = row.getBoundingClientRect();
  if (box.bottom > 0 && box.top < window.innerHeight) return;
  state.offscreen = { id, name };
  renderNotices();
}

export const studioLibrary = {
  activeJobs: Promise.resolve(),
  init(callbacks: LibraryCallbacks) {
    state.callbacks = callbacks || {};
    render();
    void refresh();
    this.activeJobs = adoptActiveJobs();
    // The page's uploads and retries show as rows here. A job that finishes
    // or fails reloads the list: it is now a saved recording, or the server lists the failure.
    uploadQueue.subscribe((event) => {
      if (event.type === 'progress') {
        if (patchJobRow(list, event.id, rowContext())) markShown();
        return;
      }
      if (event.type === 'retried') {
        if (!removeErrored(event.id)) render();
        return;
      }
      render();
      if (event.type === 'failed') noteFailure(event.id, event.name);
      if (event.type === 'done' || event.type === 'failed') void refresh();
    });
    // In the browser build every tab shares one store, so a recording saved, imported or
    // deleted, or an analysis failing, in any tab reloads the list.
    if (device) {
      device().then(
        (operations) => {
          operations.watchSessions(() => {
            void refresh();
          });
          operations.watchFailedJobs(() => {
            void refresh();
          });
        },
        () => {
          // Without storage the list's own load fails and shows its error.
        }
      );
    }
  },
  refresh,
  removeLocal,
  undoInRow: undoSlot.inRow,
  removeErrored,
  setErroredBusy,
  focusRow,
  /** Leaving the compare view: focus returns to Select, and a desktop list opens its latest recording again. */
  leaveCompare() {
    selectButton.focus();
    openLatest();
  },
  markOpen,
  rows,
  indexOf,
  labelOf,
  fileOf,
  reference: references.current,
  async referencePair(id: string) {
    // A direct link can finish opening its reading before the library has loaded the reference.
    await ready;
    return references.pair(id, state.sessions);
  },
  chooseSecond: (id: string) => select.enter(id),
  askDelete: select.askDelete,
};
