/*
 * Home's "Recordings and practice" (HOME.md): the head with the month line and Add recordings, the
 * notices for news no visible row carries, the eight newest entries as List rows, and "See all N in
 * Studio". Recordings, uploads and failed analyses are the Studio library's rows (list-rows.ts);
 * practice days and takes are Home's, on the same List row parts. A delete in progress shows the
 * Undo bar in its row's place. Exercise names, labels and reasons are user or server text.
 */
import type { Contracts } from '../application/contracts';
import { UPLOAD_ACCEPT } from '../application/upload-formats';
import { button } from '../components/button';
import { chip } from '../components/chip';
import { icon } from '../components/icons';
import { listRow, rowMore, rowText } from '../components/list-row';
import { notice } from '../components/notice';
import { sectionHeader } from '../components/section-header';
import { skeleton } from '../components/skeleton';
import * as M from '../home-math';
import * as J from '../job-rows';
import { batchNotice } from '../list-notices';
import { deleteItem, deletesReachable, failedRow, jobRow, patchJobRow, pitchValue, queueFailures, runningJobs, sessionRow, type RowContext } from '../list-rows';
import { pendingDeletes } from '../pending-deletes';
import * as F from '../recordings-format';
import { el } from '../shared/dom-helpers';
import { uploadQueue } from '../upload-queue';

type Session = Contracts['SessionList']['items'][number];

export interface RecordingsInput {
  loaded: boolean;
  /** The last session-list load failed. */
  failed: boolean;
  sessions: Session[];
  errored: J.FailedJob[];
  practiceRecords: M.PracticeRecord[];
  targets: RowContext['targets'];
  nearMargins: RowContext['nearMargins'];
  /** Job id -> "analyzing" while a practice take's own analysis still runs. */
  practiceWatch: Record<string, string>;
  expanded: Record<string, boolean>;
  busy: Record<string, boolean>;
  retryErrors: Record<string, string>;
  /** A failure this visit learned about whose row is not on screen. */
  offscreen: string | null;
  /** The last delete or cancel that failed, in words. */
  actionError: string | null;
  /** The Undo bar and the list position of the row it stands in for. */
  undo: { node: HTMLElement; at: number } | null;
  now: number;
  on: {
    open(sessionId: string): void;
    deleteSession(id: string, name: string, inRow: boolean): void;
    deletePractice(records: M.PracticeRecord[], label: string): void;
    retry(jobs: J.FailedJob[]): void;
    dismiss(uploadId: string): void;
    cancel?: (jobId: string) => void;
    toggle(clusterKey: string): void;
    upload(files: FileList): void;
    reload(): void;
  };
}

/** Home shows this many entries; Studio holds the rest. */
const SHOWN = 8;

interface Entry { at: number; failed?: boolean; node(): HTMLElement[] }

function practiceCaption(timestamp: string | undefined, now: number, parts: Array<string | null>) {
  const today = timestamp && new Date(timestamp).toDateString() === new Date(now).toDateString();
  return 'Practice: ' + [today ? 'today' : F.dateLabel(timestamp), ...parts].filter(Boolean).join(', ');
}

function inside(percent: number | null | undefined) {
  return percent == null ? null : Math.round(percent) + ' % inside your band';
}

// A take Practice saved. It opens in Studio once its analysis is saved, and says so while it runs.
// Inside an open practice day a take is "Take 2", and its caption drops the day the row above names.
function takeRow(rec: M.PracticeRecord, input: RecordingsInput, sessionIds: Set<string>, take?: number) {
  const exercise = rec.exercise || 'Free practice';
  const name = take ? 'Take ' + take : exercise;
  const linked = rec.session_id && sessionIds.has(rec.session_id) ? rec.session_id : null;
  const analyzing = !linked && !!rec.session_id && input.practiceWatch[rec.session_id] === 'analyzing';
  const parts = [F.clock(rec.duration_seconds), inside(rec.percent_in_target)];
  const caption = take ? parts.filter(Boolean).join(', ') : practiceCaption(rec.timestamp, input.now, parts);
  const status: Node[] = analyzing ? [chip({ text: J.stateLabel('analyzing') })] : [];
  const text = rowText(name, [document.createTextNode(caption), ...status]);
  const main = linked
    ? el('button', { class: 'va-row__main', attrs: { type: 'button' }, on: { click: () => input.on.open(linked) }, children: text })
    : el('div', { class: 'va-row__main', children: text });
  const label = take ? exercise + ', take ' + take : exercise;
  return listRow('practice', { 'data-practice-id': rec.id }, [main, pitchValue(rec.median_pitch_hz, input.targets, input.nearMargins),
    rowMore(label, caption, () => [deleteItem('Delete take', () => input.on.deletePractice([rec], label))])]);
}

// A practice day: one row for several takes of one exercise, expanding to the takes.
function dayRows(cluster: M.PracticeCluster, input: RecordingsInput, sessionIds: Set<string>) {
  const name = cluster.exercise || 'Free practice';
  const open = !!input.expanded[cluster.key];
  const caption = practiceCaption(cluster.takes[0]?.timestamp, input.now,
    [cluster.takeCount + ' takes', F.clock(cluster.totalSeconds), inside(cluster.medianPercentInTarget)]);
  const main = el('button', {
    class: 'va-row__main', attrs: { type: 'button', 'aria-expanded': String(open) },
    on: { click: () => input.on.toggle(cluster.key) }, children: rowText(name, [document.createTextNode(caption)]),
  });
  const takes = 'all ' + cluster.takeCount + ' takes';
  const row = listRow('practice-day', { 'data-cluster': cluster.key }, [main, pitchValue(cluster.medianPitchHz, input.targets, input.nearMargins),
    rowMore(name, caption, () => [deleteItem('Delete ' + takes, () => input.on.deletePractice(cluster.takes, name + ', ' + takes))])]);
  if (!open) return [row];
  return [row, el('div', { class: 'va-home-list__takes', attrs: { role: 'listitem' }, children: [
    el('div', { class: 'va-rows', attrs: { role: 'list', 'aria-label': name + ' takes' }, children: cluster.takes.map((rec, i) => takeRow(rec, input, sessionIds, cluster.takes.length - i)) }),
  ] })];
}

// Every entry newest first: the page's running uploads and its unlisted failures (no time yet),
// then practice days and takes, recordings and listed failures by time. A take's own analysis
// shows in the take, not as a second row.
function entries(input: RecordingsInput, ctx: RowContext): Entry[] {
  const sessionIds = new Set(input.sessions.map(session => session.id));
  const practiceJobs = new Set(input.practiceRecords.map(rec => rec.session_id).filter(Boolean));
  const withReason = (job: J.FailedJob) => (input.retryErrors[job.id] ? { ...job, error: input.retryErrors[job.id] } : job);
  const untimed = Infinity;
  return [
    ...runningJobs().map(([id, entry]) => ({ at: untimed, node: () => [jobRow(id, entry, ctx)] })),
    ...queueFailures(input.errored).filter(failure => !pendingDeletes.isPending('session:' + failure.job.id)).map(failure => ({ at: untimed, failed: true, node: () => [failedRow(withReason(failure.job), ctx,
      failure.hasJob ? undefined : () => input.on.dismiss(failure.job.id))] })),
    ...M.clusterPractice(input.practiceRecords).map(cluster => ({ at: cluster.at, node: () => (cluster.takeCount === 1
      ? [takeRow(cluster.takes[0], input, sessionIds)] : dayRows(cluster, input, sessionIds)) })),
    ...input.sessions.filter(session => !practiceJobs.has(session.id))
      .map(session => ({ at: Date.parse(session.timestamp) || 0, node: () => [sessionRow(session, ctx)] })),
    ...input.errored.filter(job => !practiceJobs.has(job.id) && !uploadQueue.jobs.has(job.id))
      .map(job => ({ at: Date.parse(job.timestamp || '') || 0, failed: true, node: () => [failedRow(withReason(job), ctx)] })),
  ].sort((a, b) => (a.at === b.at ? 0 : b.at > a.at ? 1 : -1));
}

function addButton(input: RecordingsInput) {
  // Visually hidden rather than `hidden`, so the picker also opens from the keyboard in every browser.
  const picker = el('input', { class: 'sr-only', attrs: { type: 'file', accept: UPLOAD_ACCEPT, multiple: '', tabindex: '-1', 'aria-hidden': 'true' } });
  picker.addEventListener('change', () => {
    if (picker.files && picker.files.length) input.on.upload(picker.files);
    picker.value = '';
  });
  const add = button({ label: 'Add recordings', kind: 'secondary', onPress: () => picker.click() });
  add.prepend(icon('upload'));
  return el('div', { class: 'va-home-list__add', children: [add, picker,
    el('span', { class: 'va-home-list__drop', text: 'or drop files anywhere' })] });
}

// A failure out of view: its reason, Try again where it can help, and a Secondary Delete.
function failureNotice(job: J.FailedJob, input: RecordingsInput) {
  const name = F.displayName(job);
  const remove = { label: 'Delete', onPress: () => input.on.deleteSession(job.id, name, false) };
  const retry = J.canTryAgain(job) ? { label: J.TRY_AGAIN, onPress: () => input.on.retry([job]) } : null;
  const actions = deletesReachable() ? [retry, remove] : [retry];
  return notice({ kind: 'error', title: name + " couldn't be analyzed", caption: input.retryErrors[job.id] || J.failureReason(job),
    actions: actions.filter((action): action is NonNullable<typeof action> => action !== null) });
}

// Notice nodes are kept while their news is the same, so a repaint does not announce them again.
const kept = new Map<string, HTMLElement>();

function notices(input: RecordingsInput, host: HTMLElement, empty: boolean) {
  const failure = input.offscreen ? input.errored.find(job => job.id === input.offscreen)
    ?? queueFailures(input.errored).find(item => item.job.id === input.offscreen)?.job : null;
  const batch = uploadQueue.finishedBatch();
  // Each notice's key names its news; a notice whose news is gone has no key and leaves.
  const wanted: Array<[string | null, () => HTMLElement | null]> = [
    [input.actionError ? 'action-' + input.actionError : null, () => notice({ kind: 'error', title: input.actionError ?? '' })],
    [input.failed && empty ? 'failed' : null, () => notice({ kind: 'error', title: "Your recordings didn't load", caption: 'Your recordings are still saved.',
      actions: [{ label: J.TRY_AGAIN, onPress: input.on.reload }] })],
    [failure ? 'failure-' + failure.id + (input.retryErrors[failure.id] ?? '') : null, () => (failure ? failureNotice(failure, input) : null)],
    // A kept notice outlives the section it was made in, so Show looks in the whole Home view.
    [batch ? 'batch-' + batch.id : null, () => batchNotice(document.getElementById('home-view') ?? host, jobs => input.on.retry(jobs))],
  ];
  const shown: HTMLElement[] = [];
  for (const [key, make] of wanted) {
    const node = key === null ? null : kept.get(key) ?? make();
    if (key !== null && node) { kept.set(key, node); shown.push(node); }
  }
  for (const [key, node] of kept) if (!shown.includes(node)) kept.delete(key);
  return shown;
}

// The rows' context from the last paint, so a progress event can patch its row in place.
let painted: RowContext | null = null;

/** Updates a running job's row for a progress event; false when the row is not on screen. */
export function patchJob(host: HTMLElement, jobId: string) {
  return painted !== null && patchJobRow(host, jobId, painted);
}

/**
 * The block: the head, its notices, the rows (or Skeleton rows while loading) and the Studio link.
 * `counted` hears the number of entries the live region announces.
 */
export function recordingsSection(input: RecordingsInput, counted: (entries: number) => void): HTMLElement {
  const ctx: RowContext = {
    picking: false, picks: [], practice: {}, targets: input.targets, nearMargins: input.nearMargins, busy: input.busy,
    onPick() {}, onSelect: input.on.open, onCancel: input.on.cancel,
    onDelete: id => input.on.deleteSession(id, labelOf(input, id), true),
    onRetry: id => { const job = input.errored.find(e => e.id === id) ?? queueFailures(input.errored).find(f => f.job.id === id)?.job; if (job) input.on.retry([job]); },
  };
  painted = ctx;
  const all = input.loaded ? entries(input, ctx) : [];
  // The live region counts recordings, practice and running uploads; a failed analysis is none.
  // While the list loads, the Skeleton announces it instead.
  if (input.loaded) counted(all.filter(entry => !entry.failed).length);
  const rows = all.slice(0, SHOWN).flatMap(entry => entry.node());
  if (input.undo) rows.splice(Math.min(input.undo.at, rows.length), 0, el('div', { class: 'va-undo-slot', attrs: { role: 'listitem' }, children: [input.undo.node] }));
  const line = all.length ? M.monthLine(input.sessions, input.practiceRecords, input.now) : null;
  const studio = input.sessions.length + input.errored.length;
  const section = el('section', { class: 'va-home-list', attrs: { 'data-block': 'recordings', 'aria-labelledby': 'home-list-title' } });
  section.append(
    sectionHeader({ title: 'Recordings and practice', id: 'home-list-title', caption: line ?? undefined, controls: [addButton(input)] }),
    ...notices(input, section, !all.length),
    input.loaded ? el('div', { class: 'va-rows', attrs: { role: 'list', 'aria-label': 'Recordings and practice' }, children: rows })
      : skeleton({ shapes: ['row', 'row', 'row'], label: 'Loading your recordings' }),
  );
  if (all.length > SHOWN) section.append(el('a', { class: 'va-link va-home-list__all', attrs: { href: '#studio' }, text: 'See all ' + studio + ' in Studio' }));
  return section;
}

function labelOf(input: RecordingsInput, id: string) {
  const item = input.sessions.find(session => session.id === id) ?? input.errored.find(job => job.id === id);
  return item ? F.displayName(item) : 'recording';
}
