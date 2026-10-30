import {applicationMode} from './application/bootstrap';
import type {Contracts} from './application/contracts';
import type {SessionSummary} from './application/generated';
import {bandReading} from './band-status';
import type {ActionItem} from './components/action-sheet';
import {bandScale} from './components/band-scale';
import {button} from './components/button';
import {chip} from './components/chip';
import {listRow, rowMore, rowProgress, rowText} from './components/list-row';
import {CHANNEL_DISPLAY} from './home-channels';
import * as J from './job-rows';
import * as F from './recordings-format';
import {el} from './shared/dom-helpers';
import * as L from './studio/studio-library-logic';
import {uploadQueue, type UploadEntry} from './upload-queue';

/*
 * The recording rows Home and the Studio library share (DESIGN-COMPONENTS.md §5, List row;
 * SYSTEM-STATES.md §2): a saved recording with its inline pitch scale, the page's own uploads
 * (Uploading, Queued, Analyzing with its bar and Cancel) and failed analyses (Couldn't finish with
 * Try again, Not analyzed with Analyze). Labels, filenames and reasons are user or server text.
 */

/** What the rows read from their list and the actions they report. */
export interface RowContext {
  picking: boolean;
  picks: string[];
  practice: Record<string, boolean>;
  targets: NonNullable<Contracts['SessionList']['targets']>;
  nearMargins: NonNullable<Contracts['SessionList']['near_margins']>;
  busy: Record<string, boolean>;
  onSelect?: (id: string) => void;
  onPick(id: string): void;
  onDelete?: (id: string, options?: {errored: boolean}) => void;
  onRetry?: (id: string) => void;
  onCancel?: (id: string) => void;
}

const PITCH = CHANNEL_DISPLAY.f0;

/**
 * True when a delete can be sent now. The browser build deletes in this browser; the server build
 * needs its server, and the only reachability signal the app has is the browser's connection, the
 * one the header's Offline chip shows.
 */
export function deletesReachable() {
  return applicationMode !== 'http' || window.navigator.onLine !== false;
}

/** The ⋯ menu's delete item: disabled with "needs the server" while a delete cannot be sent. */
export function deleteItem(label: string, onSelect: () => void): ActionItem {
  return {label, icon: 'trash-2', onSelect, unavailable: deletesReachable() ? undefined : 'needs the server'};
}

// The median pitch in its status ink over an inline band-scale; the scale's own head is hidden
// in rows, so the status phrase is read out after the number.
export function pitchValue(value: number | null | undefined, targets: RowContext['targets'], nearMargins: RowContext['nearMargins']) {
  if (value == null || !isFinite(value)) return null;
  const served = targets.pitch;
  const band = served ? {low: served.low, high: served.high} : null;
  const reading = bandReading('pitch', value, band, 'Hz', {marginSt: nearMargins.pitch});
  return el('div', {class: 'va-row__value', children: [
    el('span', {class: 'va-row__num', attrs: {'data-status': reading.state}, text: Math.round(value) + ' Hz'}),
    reading.text ? el('span', {class: 'sr-only', text: ', ' + reading.text}) : null,
    bandScale({metric: 'pitch', size: 'inline', label: 'Pitch', value, band, reading, unit: 'Hz', fallback: {min: PITCH.min, max: PITCH.max}}),
  ]});
}

export function sessionRow(session: SessionSummary, ctx: RowContext) {
  const name = F.displayName(session);
  const caption = L.rowCaption(session, !!ctx.practice[session.id]);
  const pick = ctx.picks.indexOf(session.id);
  const main = el('button', {
    class: 'va-row__main',
    attrs: ctx.picking ? {type: 'button', 'aria-pressed': String(pick >= 0), 'aria-label': 'Pick ' + name} : {type: 'button'},
    on: {click: () => { if (ctx.picking) ctx.onPick(session.id); else ctx.onSelect?.(session.id); }},
    children: [
      ctx.picking ? el('span', {class: 'va-row__pick', attrs: {'aria-hidden': 'true'}, text: pick >= 0 ? String(pick + 1) : ''}) : null,
      ...rowText(name, [document.createTextNode(caption)]),
    ],
  });
  return listRow('done', {'data-session-id': session.id}, [main, pitchValue(session.headlines?.f0, ctx.targets, ctx.nearMargins),
    rowMore(name, caption, () => [deleteItem('Delete recording', () => ctx.onDelete?.(session.id))])]);
}

function jobState(entry: UploadEntry): J.JobRowState {
  if (!entry.hasJob) return 'uploading';
  return entry.status === 'analyzing' ? 'analyzing' : 'queued';
}

// The page's jobs that wait or run before this one. The server may hold others this page did not start.
function jobsAhead(jobId: string) {
  let ahead = 0;
  for (const [id, entry] of uploadQueue.jobs) {
    if (id === jobId) break;
    if (entry.hasJob && entry.status !== 'error') ahead += 1;
  }
  return ahead;
}

// "Waits for 2 others" while queued, the analyzer's own words while it runs ("Measuring resonance").
function jobCaption(id: string, entry: UploadEntry, state: J.JobRowState): Node[] {
  if (state === 'queued') {
    const ahead = jobsAhead(id);
    return [chip({text: J.stateLabel(state)}), ahead ? el('span', {class: 'va-row__status', text: 'Waits for ' + ahead + (ahead === 1 ? ' other' : ' others')}) : null]
      .filter((node): node is HTMLElement => node !== null);
  }
  const words = state === 'analyzing' && entry.progress ? entry.progress : J.stateLabel(state);
  return [el('span', {class: 'va-row__status', text: words})];
}

/** A file this page is uploading or analyzing: its state, and while analyzing its bar and Cancel. */
export function jobRow(id: string, entry: UploadEntry, ctx: RowContext) {
  const state = jobState(entry);
  const name = F.displayName({filename: entry.filename});
  const cancel = state === 'analyzing' && ctx.onCancel ? button({
    label: 'Cancel', kind: 'quiet', dense: true, onPress: () => ctx.onCancel?.(id),
  }) : null;
  cancel?.setAttribute('aria-label', 'Cancel analyzing ' + name);
  cancel?.classList.add('va-row__end');
  return listRow(state, {'data-job-id': id}, [
    el('div', {class: 'va-row__main', children: rowText(name, jobCaption(id, entry, state))}),
    state === 'analyzing' ? rowProgress(entry.fraction ?? 0) : null,
    cancel,
  ]);
}

/** Updates an upload's row for a progress event, rebuilding it only when its state changes. */
export function patchJobRow(host: HTMLElement, jobId: string, ctx: RowContext) {
  const entry = uploadQueue.jobs.get(jobId);
  const current = [...host.querySelectorAll<HTMLElement>('[data-job-id]')].find(node => node.getAttribute('data-job-id') === jobId);
  if (!entry || !current) return false;
  const state = jobState(entry);
  if (current.getAttribute('data-row-state') !== state) { current.replaceWith(jobRow(jobId, entry, ctx)); return true; }
  current.querySelector('.va-row__progress')?.replaceWith(rowProgress(entry.fraction ?? 0));
  const status = current.querySelector('.va-row__status');
  if (status && state === 'analyzing') status.textContent = entry.progress || J.stateLabel(state);
  return true;
}

/**
 * A failed analysis in its row: Couldn't finish with the reason and Try again while it can help,
 * or Not analyzed with Analyze. Delete is in ⋯; a file that never reached the server has no job to
 * delete, so it offers Dismiss.
 */
export function failedRow(job: J.FailedJob, ctx: RowContext, dismiss?: () => void) {
  const name = F.displayName(job);
  const state = J.failedState(job);
  const busy = !!ctx.busy[job.id];
  const cancelled = state === 'cancelled';
  const caption: Node[] = cancelled ? [document.createTextNode(J.stateLabel(state))] : [
    chip({text: J.stateLabel(state), kind: 'error'}),
    ...J.failureDetails(job, {reason: 'va-row__reason', hint: 'va-row__reason'}),
  ];
  const retry = !dismiss && J.canTryAgain(job) ? button({
    label: cancelled ? 'Analyze' : J.TRY_AGAIN, kind: cancelled ? 'quiet' : 'secondary', dense: true, disabled: busy,
    onPress: () => { if (!ctx.busy[job.id]) ctx.onRetry?.(job.id); },
  }) : null;
  retry?.setAttribute('aria-label', (cancelled ? 'Analyze ' : J.TRY_AGAIN + ' ') + name);
  retry?.classList.add('va-row__retry');
  const end = dismiss ? button({label: 'Dismiss', kind: 'quiet', dense: true, onPress: dismiss})
    : rowMore(name, J.stateLabel(state), () => [deleteItem('Delete recording', () => { if (!ctx.busy[job.id]) ctx.onDelete?.(job.id, {errored: true}); })]);
  if (dismiss) end.setAttribute('aria-label', 'Dismiss ' + name);
  end.classList.add('va-row__end');
  if (busy) end.setAttribute('disabled', '');
  return listRow(state, {'data-errored-id': job.id}, [el('div', {class: 'va-row__main', children: rowText(name, caption)}), retry, end]);
}

/** The page's failed uploads and analyses that the loaded errored list does not carry yet. */
export function queueFailures(errored: J.FailedJob[]) {
  const listed = new Set(errored.map(e => e.id));
  const failed: Array<{job: J.FailedJob; hasJob: boolean}> = [];
  uploadQueue.jobs.forEach((entry, id) => {
    if (entry.status !== 'error' || listed.has(id)) return;
    failed.push({job: {id, filename: entry.filename, error: entry.message, code: entry.code}, hasJob: entry.hasJob});
  });
  return failed;
}

export function runningJobs() {
  const running: Array<[string, UploadEntry]> = [];
  uploadQueue.jobs.forEach((entry, id) => { if (entry.status !== 'error') running.push([id, entry]); });
  return running;
}
