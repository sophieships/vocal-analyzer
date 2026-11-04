import {device} from '../application/bootstrap';
import {audioPrivacy} from '../audio-privacy';
import type {Contracts} from '../application/contracts';
import type {SessionSummary} from '../application/generated';
import {button} from '../components/button';
import {emptyState} from '../components/empty-state';
import {icon} from '../components/icons';
import {notice} from '../components/notice';
import {searchField} from '../components/search-field';
import {segmented} from '../components/segmented';
import {skeleton} from '../components/skeleton';
import type * as J from '../job-rows';
import {pendingDeletes} from '../pending-deletes';
import {runtimeUsableWithoutAsking} from '../runtime-consent';
import * as F from '../recordings-format';
import {el} from '../shared/dom-helpers';
import {uploadQueue} from '../upload-queue';
import {batchNotice, showErrored} from '../list-notices';
import {failedRow, jobRow, patchJobRow, queueFailures, runningJobs, sessionRow, type RowContext} from '../list-rows';
import {parseTimestamp} from './compare-logic';
import {listAll, practiceIds} from './library-data';
import {parseRoute} from './routes';
import * as L from './studio-library-logic';
import {createSelectMode} from './studio-select';

/*
 * The Recordings library at #recordings (LIBRARY.md): title and Add recording, name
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
  offscreen: null as {id: string; name: string} | null,
  callbacks: {} as LibraryCallbacks,
};

// The controls above the list are built once, so typing in the search keeps focus and the
// filter keeps its pressed segment while the list re-renders below them.
const search = searchField({label: 'Search recordings', placeholder: 'Search names', onInput(value) { state.query = value; renderList(); }});
const filter = segmented<L.LibraryFilter>({label: 'Show', value: 'all', onChange(value) { state.filter = value; renderList(); }, options: [
  {value: 'all', label: 'All'}, {value: 'recordings', label: 'Recordings'}, {value: 'practice', label: 'Practice'},
]});
const selectButton = button({label: 'Select', kind: 'secondary', onPress: () => select.enter()});
const add = button({label: 'Add recording', kind: 'primary', dense: true, onPress: () => state.callbacks.onUpload?.()});
add.prepend(icon('upload'));
const head = el('div', {class: 'va-library__head', children: [el('h1', {class: 'va-library__title', attrs: {id: 'studio-library-title'}, text: 'Recordings'}), add]});
const tools = el('div', {class: 'va-library__tools', children: [el('div', {class: 'va-library__search', children: [search.root, selectButton]}), filter]});
const notices = el('div', {class: 'va-library__notices'});
const list = el('div', {class: 'va-library__list'});
const select = createSelectMode({
  sessions: () => state.sessions, errored: () => state.errored, withTime: () => state.withTime, render: () => render(),
  focusSelect: () => selectButton.focus(),
  onCompare: (a, b) => state.callbacks.onCompare?.(a, b),
  onDelete: ids => state.callbacks.onDelete?.(ids),
});
let noticeKey = '';
// A delete from this list shows its Undo bar in the deleted row's place: between the rows that
// were beside it, found again by id after the list re-renders.
let undoSlot: {key: string; next: string | null; previous: string | null} | null = null;

if (host) {
  host.append(head, select.head, tools, notices, list, select.bar);
  host.addEventListener('keydown', event => { if (event.key === 'Escape') select.leave(true); });
}

function rowContext(): RowContext {
  const {onSelect, onRetry, onCancel, onReanalyze} = state.callbacks;
  return {
    selecting: select.active(), selected: select.selected, withTime: state.withTime, targets: state.targets,
    nearMargins: state.nearMargins, busy: state.busy, onSelect, onRetry, onCancel, onReanalyze,
    onToggle: id => { select.toggle(id); rowOf(id)?.querySelector<HTMLElement>('.va-row__main')?.focus(); },
    onDelete: id => { const at = indexOf(id); void select.askDelete([id], document.activeElement as HTMLElement | null).then(deleted => { if (deleted) focusAfterDelete(at); }); },
  };
}

// After a row's own delete: the row now in its place, the Empty state's Upload when none is left.
function focusAfterDelete(at: number) {
  const left = rows();
  const row = left.length ? left[Math.min(at, left.length - 1)] : null;
  (row?.querySelector<HTMLElement>('button') ?? list.querySelector<HTMLElement>('.va-empty button') ?? selectButton).focus();
}

const wideEnough = () => !!window.matchMedia?.('(min-width: 1024px)').matches;
const nothingOpen = () => { const r = parseRoute(); return state.loaded && r.route === 'recordings' && !r.arg && wideEnough(); };

// From 1024 px a list with nothing open opens its latest recording (LIBRARY.md); the URL is
// replaced, so Back never lands on the empty state. Without the analyzer nothing opens by itself.
function openLatest() {
  const id = nothingOpen() ? L.latestId(state.sessions) : null;
  if (id) void runtimeUsableWithoutAsking().then(ok => { if (ok && nothingOpen()) state.callbacks.onOpenLatest?.(id); });
}

// Notices only for news no visible row carries: the list failing to load, a failure scrolled
// out of view, a finished batch. The slot is rebuilt only when that set changes, so each notice
// is announced once.
function renderNotices() {
  if (!host) return;
  const batch = uploadQueue.finishedBatch();
  const loadFailed = state.failed && !hasRows();
  const key = [loadFailed ? 'failed' : '', state.offscreen?.id ?? '', batch ? batch.id : ''].join('|');
  if (key === noticeKey) return;
  noticeKey = key;
  const offscreen = state.offscreen;
  notices.replaceChildren(...[
    loadFailed ? notice({kind: 'error', title: "The library didn't load", caption: 'Your recordings are still saved.',
      actions: [{label: 'Try again', onPress: () => { void refresh(); }}]}) : null,
    offscreen ? notice({kind: 'error', title: "Couldn't finish " + offscreen.name, actions: [
      {label: 'Show it', onPress: () => { state.offscreen = null; renderNotices(); showErrored(host, offscreen.id); }},
      {label: 'Dismiss', kind: 'quiet', onPress: () => { state.offscreen = null; renderNotices(); }},
    ]}) : null,
    batchNotice(host, state.callbacks.onRetryBatch),
  ].filter((node): node is HTMLElement => node !== null));
}

function hasRows() {
  return state.sessions.length > 0 || state.errored.length > 0 || uploadQueue.jobs.size > 0;
}

interface ListItem {
  at: number | null;
  practice: boolean;
  name: {label?: string | null; filename?: string | null};
  node(): HTMLElement;
}

// Every row the list can show: the page's running uploads and its failures the server does not
// list yet (both newest, with no time), then the listed failures and recordings.
function items(ctx: RowContext): ListItem[] {
  return [
    ...runningJobs().map(([id, entry]) => ({at: null, practice: false, name: {filename: entry.filename}, node: () => jobRow(id, entry, ctx)})),
    ...queueFailures(state.errored).map(failure => ({
      at: null, practice: false, name: failure.job,
      node: () => failedRow(failure.job, ctx, failure.hasJob ? undefined : () => uploadQueue.dismiss(failure.job.id)),
    })),
    ...state.errored.map(job => ({at: parseTimestamp(job), practice: false, name: job, node: () => failedRow(job, ctx)})),
    ...state.sessions.map(session => ({
      at: parseTimestamp(session), practice: !!state.practice[session.id], name: session, node: () => sessionRow(session, ctx),
    })),
  ];
}

function weekSection(group: L.WeekGroup<ListItem>) {
  return el('section', {class: 'va-week', children: [
    el('h2', {class: 'va-week__heading', children: group.range
      ? [el('span', {text: group.name}), document.createTextNode(' '), el('span', {class: 'va-week__range', text: group.range})]
      : [el('span', {text: group.name})]}),
    el('div', {class: 'va-rows', attrs: {role: 'list'}, children: group.items.map(item => item.node())}),
  ]});
}

function renderList() {
  renderRows();
  placeUndo();
}

const rowId = (row: Element | null | undefined) => row?.getAttribute('data-session-id') ?? row?.getAttribute('data-errored-id') ?? null;

/**
 * Keeps `sessionId`'s place for its delete's Undo bar, as pending-deletes' `inRow`, whose
 * `focusNext` focuses the row then in that place; undefined when the row isn't listed.
 */
function undoInRow(sessionId: string) {
  const row = rowOf(sessionId);
  if (!row) return undefined;
  const at = [...rows()].indexOf(row);
  undoSlot = {key: 'session:' + sessionId, next: rowId(row.nextElementSibling), previous: rowId(row.previousElementSibling)};
  return {focusNext: () => pendingDeletes.focusRowAt(rows(), at)};
}

function placeUndo() {
  const bar = undoSlot && pendingDeletes.inRowBar(undoSlot.key);
  if (!undoSlot || !bar) { undoSlot = null; return; }
  const slot = el('div', {class: 'va-undo-slot', attrs: {role: 'listitem'}, children: [bar]});
  const next = undoSlot.next && rowOf(undoSlot.next);
  const previous = undoSlot.previous && rowOf(undoSlot.previous);
  if (next) next.before(slot);
  else if (previous) previous.after(slot);
  else (list.querySelector('.va-rows') ?? list).append(slot);
}

// The body under the controls: Skeleton rows while the first load runs, the error notice alone
// when it failed, the Empty state with the one Upload action, no matches, or the week groups.
function renderRows() {
  if (!host) return;
  const any = hasRows();
  // While a delete's Undo bar holds the last row's place, the list stays and the Empty state waits.
  const undoing = !!undoSlot && !!pendingDeletes.inRowBar(undoSlot.key);
  const selecting = select.active();
  head.hidden = selecting;
  add.hidden = state.loaded && !any && !undoing;
  tools.hidden = !any || selecting;
  if (!state.loaded) {
    list.replaceChildren(...(state.failed ? [] : [skeleton({shapes: ['row', 'row', 'row'], label: 'Loading your recordings'})]));
    return;
  }
  if (!any && undoing) {
    list.replaceChildren(el('div', {class: 'va-rows', attrs: {role: 'list'}}));
    return;
  }
  if (!any) {
    list.replaceChildren(emptyState({
      title: 'No recordings yet', body: 'Add a recording to see its pitch, resonance and expressiveness against your bands.',
      action: {label: 'Upload a recording', onPress: () => state.callbacks.onUpload?.()}, note: audioPrivacy(),
    }));
    return;
  }
  const shown = items(rowContext()).filter(item => L.passesFilter(item.practice, state.filter) && L.matchesSearch(item.name, state.query));
  if (!shown.length) {
    const query = state.query.trim();
    list.replaceChildren(el('div', {class: 'va-library__none', attrs: {role: 'status'}, children: query ? [
      el('p', {text: 'No recordings match “' + query + '”.'}),
      button({label: 'Clear', kind: 'quiet', onPress: () => { search.clear(); search.input.focus(); }}),
    ] : [el('p', {text: state.filter === 'practice' ? 'No practice takes yet.' : 'No recordings outside Practice yet.'})]}));
    return;
  }
  list.replaceChildren(...L.groupByWeek(shown, item => item.at, new Date()).map(weekSection));
  markOpen(document.getElementById('dashboard')?.dataset.studioPage === 'library' ? null : undefined);
}

// Beside a reading (the desktop rail), the open recording's row is marked current. Closing a
// reading replaces the URL without a hashchange, so app.ts calls this as the page switches too,
// with null for the library page.
function markOpen(open: string | null = parseRoute().arg) {
  for (const row of rows()) {
    const main = row.querySelector('.va-row__main');
    if (row.getAttribute('data-session-id') === open) main?.setAttribute('aria-current', 'page');
    else main?.removeAttribute('aria-current');
  }
}
window.addEventListener('hashchange', () => {
  markOpen();
  if (parseRoute().route !== 'recordings') select.leave(false);
  else openLatest();
});

function render() {
  renderNotices();
  renderList();
}
// The rows' trash reads the connection when built (list-rows.ts), so the list follows it.
for (const change of ['online', 'offline'] as const) window.addEventListener(change, () => { if (state.loaded) renderList(); });

// Overlapping refreshes (a save in this tab, a change in another tab, a return to Studio) can
// answer out of order, so only the latest call's answer is applied.
let refreshes = 0;

function refresh() {
  const call = ++refreshes;
  return Promise.all([listAll(), practiceIds()]).then(([data, practice]) => {
    if (call !== refreshes) return;
    // Rows behind the undo bar stay hidden until their delete is sent.
    const shown = (item: {id: string}) => !pendingDeletes.isPending('session:' + item.id);
    const next = {
      sessions: (data.items || []).filter(shown),
      errored: ((data.errored || []) as unknown as ErroredSession[]).filter(shown),
      practice: practice ?? state.practice, targets: data.targets || {}, nearMargins: data.near_margins || {},
    };
    // A reload that finds the same list (a return to Studio, a change elsewhere in the store)
    // leaves the rows, and the focus and scroll in them, in place.
    const unchanged = state.loaded && !state.failed && JSON.stringify(next) === JSON.stringify({
      sessions: state.sessions, errored: state.errored, practice: state.practice, targets: state.targets, nearMargins: state.nearMargins,
    });
    Object.assign(state, next, {loaded: true, failed: false, withTime: L.sharedDays(next.sessions)});
    select.prune(id => state.sessions.some(s => s.id === id));
    if (!unchanged) render();
    else if (undoSlot && !hasRows()) settleLastDelete();
    openLatest();
  }, error => {
    if (call !== refreshes) return;
    // A loaded list stays on screen untouched, with the focus in it; with nothing loaded the
    // error notice shows with Try again.
    console.warn('Studio library refresh failed; keeping the current list.', error);
    state.failed = true;
    if (!state.loaded || !hasRows()) render();
  });
}

// The last row's delete was sent: the Empty state takes the list's place, and focus, which was
// on the closed bar, moves to its Upload action.
function settleLastDelete() {
  const hadFocus = document.activeElement === document.body || list.contains(document.activeElement);
  renderList();
  if (hadFocus) list.querySelector<HTMLElement>('.va-empty button')?.focus();
}

// Drops a session or failure the delete just hid, so its row leaves at once; the reconciling
// refresh agrees. A no-op if the id is not listed here.
function removeLocal(sessionId: string) {
  delete state.busy[sessionId];
  const before = state.sessions.length + state.errored.length;
  state.sessions = state.sessions.filter(s => s.id !== sessionId);
  state.errored = state.errored.filter(e => e.id !== sessionId);
  select.prune(id => id !== sessionId);
  if (state.sessions.length + state.errored.length !== before) { render(); openLatest(); }
}

// Drops a failed row the person just retried; true when it left.
function removeErrored(jobId: string) {
  delete state.busy[jobId];
  const before = state.errored.length;
  state.errored = state.errored.filter(e => e.id !== jobId);
  if (state.errored.length === before) return false;
  render();
  return true;
}

function setErroredBusy(jobId: string, busy: boolean) {
  if (busy) state.busy[jobId] = true;
  else delete state.busy[jobId];
  render();
}

function rows() {
  return list.querySelectorAll<HTMLElement>('.va-row');
}

function rowOf(id: string) {
  return [...rows()].find(row => row.getAttribute('data-session-id') === id || row.getAttribute('data-errored-id') === id) ?? null;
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
  const session = state.sessions.find(s => s.id === sessionId);
  if (session) return F.displayName(session);
  const failed = state.errored.find(e => e.id === sessionId);
  return failed ? F.displayName(failed) || null : null;
}

/** The file a download saves as: the stored file name, which keeps its extension. */
function fileOf(sessionId: string) {
  const session = state.sessions.find(s => s.id === sessionId);
  return session ? session.filename || session.label || null : null;
}
// A failure that lands while its row is out of view gets a Notice that leads to it; one in a
// batch is reported by the batch's summary.
function noteFailure(id: string, name: string) {
  const row = rowOf(id);
  if (!row || uploadQueue.inBatch(id) || host?.closest('.hidden')) return;
  const box = row.getBoundingClientRect();
  if (box.bottom > 0 && box.top < window.innerHeight) return;
  state.offscreen = {id, name};
  renderNotices();
}

export const studioLibrary = {
  init(callbacks: LibraryCallbacks) {
    state.callbacks = callbacks || {};
    render();
    void refresh();
    // The page's uploads and retries show as rows here. A job that finishes
    // or fails reloads the list: it is now a saved recording, or the server lists the failure.
    uploadQueue.subscribe(event => {
      if (event.type === 'progress') { patchJobRow(list, event.id, rowContext()); return; }
      if (event.type === 'retried') { if (!removeErrored(event.id)) render(); return; }
      render();
      if (event.type === 'failed') noteFailure(event.id, event.name);
      if (event.type === 'done' || event.type === 'failed') void refresh();
    });
    // In the browser build every tab shares one store, so a recording saved, imported or
    // deleted, or an analysis failing, in any tab reloads the list.
    if (device) {
      device().then(operations => {
        operations.watchSessions(() => { void refresh(); });
        operations.watchFailedJobs(() => { void refresh(); });
      }, () => {
        // Without storage the list's own load fails and shows its error.
      });
    }
  },
  refresh,
  removeLocal,
  undoInRow,
  removeErrored,
  setErroredBusy,
  focusRow,
  /** Leaving the compare view: focus returns to Select, and a desktop list opens its latest recording again. */
  leaveCompare() { selectButton.focus(); openLatest(); },
  markOpen,
  rows,
  indexOf,
  labelOf,
  fileOf,
};
