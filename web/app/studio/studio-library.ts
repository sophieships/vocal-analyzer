import {application, device} from '../application/bootstrap';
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
import * as F from '../recordings-format';
import {el} from '../shared/dom-helpers';
import {uploadQueue} from '../upload-queue';
import {batchNotice, showErrored} from '../list-notices';
import {failedRow, jobRow, patchJobRow, queueFailures, runningJobs, sessionRow, type RowContext} from '../list-rows';
import {parseTimestamp} from './compare-logic';
import {parseRoute} from './routes';
import * as L from './studio-library-logic';

/*
 * The Studio library at #studio (STUDIO.md, Library): full width, title and Add recording, name
 * search, the All / Recordings / Practice filter, Compare by picking two, the Latest link, and the
 * rows under week headings with every row state. It reports opening, deleting, retrying,
 * cancelling and comparing to app.ts, which owns the reading at #studio/<id>.
 */

export interface LibraryCallbacks {
  onSelect?: (id: string) => void;
  onDelete?: (id: string, options?: {errored: boolean}) => void;
  onCompare?: (a: string, b: string) => void;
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
  picking: false,
  picks: [] as string[],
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
const compare = button({label: 'Compare', kind: 'quiet', onPress: () => setPicking(!state.picking)});
const add = button({label: 'Add recording', kind: 'primary', dense: true, onPress: () => state.callbacks.onUpload?.()});
add.prepend(icon('upload'));
const latest = el('a', {class: 'va-link va-library__latest'});
const tools = el('div', {class: 'va-library__tools', children: [
  search.root, el('div', {class: 'va-library__filters', children: [filter, compare]}), latest,
]});
const notices = el('div', {class: 'va-library__notices'});
const pickBar = el('div', {class: 'va-library__pick', attrs: {role: 'status'}});
const list = el('div', {class: 'va-library__list'});
let noticeKey = '';
// A delete from this list shows its Undo bar in the deleted row's place: between the rows that
// were beside it, found again by id after the list re-renders.
let undoSlot: {key: string; next: string | null; previous: string | null} | null = null;

if (host) {
  host.append(
    el('div', {class: 'va-library__head', children: [el('h1', {class: 'va-library__title', attrs: {id: 'studio-library-title'}, text: 'Library'}), add]}),
    tools, notices, pickBar, list,
  );
  host.addEventListener('keydown', event => { if (event.key === 'Escape' && state.picking) cancelPicking(); });
}

function rowContext(): RowContext {
  const {onSelect, onDelete, onRetry, onCancel} = state.callbacks;
  return {
    picking: state.picking, picks: state.picks, practice: state.practice, targets: state.targets,
    nearMargins: state.nearMargins, busy: state.busy, onSelect, onDelete, onRetry, onCancel, onPick: pick,
  };
}

function setPicking(on: boolean) {
  state.picking = on;
  state.picks = [];
  render();
}

/** Leaves picking from Cancel or Escape, back to the Compare that started it. */
function cancelPicking() {
  setPicking(false);
  compare.focus();
}

function pick(id: string) {
  const at = state.picks.indexOf(id);
  if (at >= 0) state.picks.splice(at, 1);
  else state.picks = state.picks.concat(id).slice(-2);
  render();
  rowOf(id)?.querySelector<HTMLElement>('.va-row__main')?.focus();
}

function renderPickBar() {
  pickBar.hidden = !state.picking;
  if (!state.picking) { pickBar.replaceChildren(); return; }
  const pair = L.comparePair(state.picks, state.sessions);
  pickBar.replaceChildren(
    el('p', {class: 'va-library__pick-text', text: pair ? pair.text
      : state.picks.length ? '1 of 2 picked. Pick one more.' : 'Pick two recordings to compare.'}),
    button({label: 'Compare these', kind: 'secondary', dense: true, disabled: !pair, onPress: () => {
      if (!pair) return;
      setPicking(false);
      state.callbacks.onCompare?.(pair.aId, pair.bId);
    }}),
    button({label: 'Cancel', kind: 'quiet', dense: true, onPress: cancelPicking}),
  );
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
    el('h2', {class: 'va-week__heading', children: [
      el('span', {text: group.name}), document.createTextNode(' '), el('span', {class: 'va-week__range', text: group.range}),
    ]}),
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
  add.hidden = state.loaded && !any && !undoing;
  tools.hidden = !any;
  compare.hidden = state.sessions.length < 2;
  compare.setAttribute('aria-pressed', String(state.picking));
  const link = L.latestLink(state.sessions);
  latest.hidden = !link;
  if (link) { latest.href = link.href; latest.textContent = link.text; }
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
window.addEventListener('hashchange', () => markOpen());

function render() {
  renderNotices();
  renderPickBar();
  renderList();
}

// Overlapping refreshes (a save in this tab, a change in another tab, a return to Studio) can
// answer out of order, so only the latest call's answer is applied.
let refreshes = 0;

async function listAll() {
  let data = await application.listSessions();
  while (data.next_cursor) {
    const page = await application.listSessions(data.next_cursor);
    data = {...data, items: data.items.concat(page.items), next_cursor: page.next_cursor};
  }
  return data;
}

// The Practice filter needs the takes Practice saved; without them every row counts as a
// recording and the rest of the library still loads.
function practiceIds(): Promise<Record<string, boolean> | null> {
  return Promise.resolve().then(() => application.listPracticeRecords()).then(data => {
    const ids: Record<string, boolean> = {};
    for (const record of data.items || []) if (record.session_id) ids[record.session_id] = true;
    return ids;
  }, error => {
    console.warn('Practice takes did not load; the Practice filter keeps its last list.', error);
    return null;
  });
}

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
    Object.assign(state, next, {loaded: true, failed: false});
    state.picks = state.picks.filter(id => state.sessions.some(s => s.id === id));
    if (!unchanged) render();
    else if (undoSlot && !hasRows()) settleLastDelete();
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
  state.picks = state.picks.filter(id => id !== sessionId);
  if (state.sessions.length + state.errored.length !== before) render();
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
    // The page's uploads and retries show as rows here as well as on Home. A job that finishes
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
  /** Focuses Compare, for leaving the compare view. */
  focusCompare() { compare.focus(); },
  markOpen,
  rows,
  indexOf,
  labelOf,
  fileOf,
};
