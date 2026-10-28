import type {Contracts} from '../application/contracts';
import type {SessionSummary} from '../application/generated';
import {bandReading} from '../band-status';
import {openActionSheet} from '../components/action-sheet';
import {bandScale} from '../components/band-scale';
import {button, iconButton} from '../components/button';
import {chip} from '../components/chip';
import {CHANNEL_DISPLAY} from '../home-channels';
import * as J from '../job-rows';
import * as F from '../recordings-format';
import {el} from '../shared/dom-helpers';
import {uploadQueue, type UploadEntry} from '../upload-queue';
import * as L from './studio-library-logic';

/*
 * The Studio library's list rows (DESIGN-COMPONENTS.md §5, List row; SYSTEM-STATES.md §2): a
 * saved recording with its inline pitch scale, the page's own uploads (Queued, Uploading,
 * Analyzing with Cancel) and failed analyses (Couldn't finish with Try again, Cancelled with
 * Analyze). Labels, filenames and reasons are user or server text, set with textContent.
 */

/** What the rows read from the library and the actions they report. studio-library.ts owns it. */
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

function row(state: string, attrs: Record<string, string>, children: Array<Node | null>) {
  return el('div', {class: 'va-row', attrs: {...attrs, 'data-row-state': state, role: 'listitem'}, children});
}

function text(name: string, caption: Node[]) {
  return [el('span', {class: 'va-row__name', text: name}), el('span', {class: 'va-row__caption', children: caption})];
}

function moreButton(name: string, caption: string, items: Parameters<typeof openActionSheet>[0]['items']) {
  const more = iconButton('ellipsis', 'More actions for ' + name);
  more.classList.add('va-row__end');
  more.addEventListener('click', () => openActionSheet({title: name, caption, opener: more, items}));
  return more;
}

// The median pitch in its status ink over an inline band-scale; the scale's own head is hidden
// in rows, so the status phrase is read out after the number.
function pitchValue(value: number | undefined, ctx: RowContext) {
  if (value == null || !isFinite(value)) return null;
  const served = ctx.targets.pitch;
  const band = served ? {low: served.low, high: served.high} : null;
  const reading = bandReading('pitch', value, band, 'Hz', {marginSt: ctx.nearMargins.pitch});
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
      ...text(name, [document.createTextNode(caption)]),
    ],
  });
  return row('done', {'data-session-id': session.id}, [main, pitchValue(session.headlines?.f0, ctx), moreButton(name, caption, [
    {label: 'Delete recording', icon: 'trash-2', onSelect: () => ctx.onDelete?.(session.id)},
  ])]);
}

function jobState(entry: UploadEntry): J.JobRowState {
  if (entry.status === 'analyzing') return 'analyzing';
  return entry.hasJob ? 'queued' : 'uploading';
}

// An analyzing row's progress bar takes the band-scale slot and moves only with the number.
function progress(entry: UploadEntry) {
  const percent = Math.max(0, Math.min(100, Math.round(entry.percent ?? 0)));
  return el('div', {class: 'va-row__progress', children: [
    el('span', {class: 'va-row__bar', attrs: {'aria-hidden': 'true'}, children: [el('i', {style: 'width:' + percent + '%'})]}),
    el('span', {class: 'va-row__pct', text: percent + ' %'}),
  ]});
}

/** A file this page is uploading or analyzing: its state, and while analyzing its progress and Cancel. */
export function jobRow(id: string, entry: UploadEntry, ctx: RowContext) {
  const state = jobState(entry);
  const name = entry.filename;
  const caption: Node[] = state === 'queued' ? [chip({text: J.stateLabel(state)})] : [document.createTextNode(J.stateLabel(state))];
  const cancel = state === 'analyzing' && ctx.onCancel ? button({
    label: 'Cancel', kind: 'quiet', dense: true, onPress: () => ctx.onCancel?.(id),
  }) : null;
  cancel?.setAttribute('aria-label', 'Cancel analyzing ' + name);
  cancel?.classList.add('va-row__end');
  return row(state, {'data-job-id': id}, [
    el('div', {class: 'va-row__main', children: text(name, caption)}),
    state === 'analyzing' ? progress(entry) : null,
    cancel,
  ]);
}

/** Updates an upload's row for a progress event, rebuilding it only when its state changes. */
export function patchJobRow(host: HTMLElement, jobId: string, ctx: RowContext) {
  const entry = uploadQueue.jobs.get(jobId);
  const current = [...host.querySelectorAll<HTMLElement>('[data-job-id]')].find(node => node.getAttribute('data-job-id') === jobId);
  if (!entry || !current) return;
  if (current.getAttribute('data-row-state') !== jobState(entry)) { current.replaceWith(jobRow(jobId, entry, ctx)); return; }
  current.querySelector('.va-row__progress')?.replaceWith(progress(entry));
}

/**
 * A failed analysis in its row: Couldn't finish with the reason and Try again while it can help,
 * or Cancelled with Analyze. Delete is in ⋯; a file that never reached the server has no job to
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
    : moreButton(name, J.stateLabel(state), [{label: 'Delete recording', icon: 'trash-2', onSelect: () => { if (!ctx.busy[job.id]) ctx.onDelete?.(job.id, {errored: true}); }}]);
  if (dismiss) end.setAttribute('aria-label', 'Dismiss ' + name);
  end.classList.add('va-row__end');
  if (busy) end.setAttribute('disabled', '');
  return row(state, {'data-errored-id': job.id}, [el('div', {class: 'va-row__main', children: text(name, caption)}), retry, end]);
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
