import { applicationMode } from './application/mode';
import { isSample } from './adapters/sample-recording';
import type { Contracts } from './application/contracts';
import type { SessionSummary } from './application/generated';
import { bandReading } from './band-status';
import { bandScale } from './components/band-scale';
import { button } from './components/button';
import { chip } from './components/chip';
import { icon } from './components/icons';
import { listRow, rowDelete, rowProgress, rowText } from './components/list-row';
import { CHANNEL_DISPLAY } from './metric-channels';
import * as J from './job-rows';
import * as F from './recordings-format';
import { setControlLocked } from './shared/control-lock';
import { el } from './shared/dom-helpers';
import * as L from './studio/studio-library-logic';
import { uploadQueue, type UploadEntry } from './upload-queue';

/*
 * The Recordings library's rows (RECORDINGS-COMPONENTS.md, Recording row;
 * SYSTEM-STATES.md §2): a saved recording with its inline pitch scale and its trash, the same row
 * as a checkbox in Select mode, an entry an older version saved with Re-analyze, the page's own
 * uploads (Uploading, Queued, Analyzing with its bar and Cancel) and failed analyses (Couldn't
 * finish with Try again, Not analyzed with Analyze). Labels, filenames and reasons are user or
 * server text.
 */

/** What the rows read from their list and the actions they report. */
export interface RowContext {
  /** Select mode: recordings are checkboxes, the trash is away. */
  selecting: boolean;
  selected: ReadonlySet<string>;
  /** Recordings whose caption carries the time of day, because another shares their day. */
  withTime: ReadonlySet<string>;
  targets: NonNullable<Contracts['SessionList']['targets']>;
  nearMargins: NonNullable<Contracts['SessionList']['near_margins']>;
  busy: Record<string, boolean>;
  onSelect?: (id: string) => void;
  onToggle(id: string): void;
  referenceMenu?(id: string, name: string): HTMLElement;
  /** Opens the delete prompt for a recording or a failed analysis. */
  onDelete(id: string, options: { errored: boolean; opener: HTMLButtonElement }): void;
  onRetry?: (id: string) => void;
  onReanalyze?: (id: string) => void;
  onCancel?: (id: string) => void;
}

const PITCH = CHANNEL_DISPLAY.f0;

/**
 * True when a delete can be sent now. The browser build deletes in this browser; the server build
 * needs its server, and the only reachability signal the app has is the browser's connection, the
 * one the header's Offline chip shows.
 */
function deletesReachable() {
  return applicationMode !== 'http' || window.navigator.onLine !== false;
}

/** The row's trash, disabled with "Needs the server" while a delete cannot be sent. */
function trash(name: string, onPress: (opener: HTMLButtonElement) => void) {
  return rowDelete(name, onPress, deletesReachable() ? undefined : 'Needs the server');
}

// The median pitch in its status ink over an inline band-scale; the scale's own head is hidden
// in rows, so the status phrase is read out after the number.
function pitchValue(session: SessionSummary, { targets, nearMargins }: RowContext) {
  const value = session.headlines?.f0;
  if (value == null || !isFinite(value)) return null;
  const lowConfidence = session.pitch_confidence === 'low';
  const served = targets.pitch;
  const band = served ? { low: served.low, high: served.high } : null;
  const reading = bandReading('pitch', value, band, 'Hz', {
    marginSt: nearMargins.pitch,
    approx: lowConfidence,
  });
  return el('div', {
    class: 'va-row__value',
    children: [
      el('span', {
        class: 'va-row__num',
        attrs: { 'data-status': reading.state },
        text: Math.round(value) + ' Hz',
      }),
      el('span', {
        class: 'va-visually-hidden',
        text: (lowConfidence ? ', lower confidence, ' : ', ') + reading.text,
      }),
      bandScale({
        metric: 'pitch',
        size: 'inline',
        label: 'Pitch',
        value,
        lowConfidence,
        band,
        reading,
        unit: 'Hz',
        fallback: { min: PITCH.min, max: PITCH.max },
      }),
    ],
  });
}

export function sessionRow(session: SessionSummary, ctx: RowContext) {
  const name = F.displayName(session);
  const older = session.has_analysis === false;
  const checked = ctx.selected.has(session.id);
  const main = el('button', {
    class: 'va-row__main',
    attrs: ctx.selecting
      ? { type: 'button', role: 'checkbox', 'aria-checked': String(checked) }
      : { type: 'button' },
    on: {
      click: () => {
        if (ctx.selecting) ctx.onToggle(session.id);
        else ctx.onSelect?.(session.id);
      },
    },
    children: [
      ctx.selecting
        ? el('span', {
            class: 'va-row__check',
            attrs: { 'aria-hidden': 'true' },
            children: [checked ? icon('check', 16) : null],
          })
        : null,
      ...rowText(name, [
        document.createTextNode(L.captionPieces(session, ctx.withTime.has(session.id)).join(', ')),
        ...(older ? [el('span', { class: 'va-row__reason', text: 'Older analysis' })] : []),
      ]),
    ],
  });
  // An entry whose analysis an older version saved has no pitch to show; Re-analyze measures it again.
  const reanalyze =
    older && ctx.onReanalyze
      ? button({
          label: 'Re-analyze',
          kind: 'secondary',
          dense: true,
          onPress: () => ctx.onReanalyze?.(session.id),
        })
      : null;
  reanalyze?.setAttribute('aria-label', 'Re-analyze ' + name);
  reanalyze?.classList.add('va-row__retry');
  const remove = ctx.selecting
    ? null
    : trash(name, (opener) => ctx.onDelete(session.id, { errored: false, opener }));
  return listRow('done', { 'data-session-id': session.id }, [
    main,
    reanalyze ?? pitchValue(session, ctx),
    remove && !older && !isSample(session.id) && ctx.referenceMenu
      ? el('div', {
          class: 'va-row__end va-row__actions',
          children: [ctx.referenceMenu(session.id, name), remove],
        })
      : remove,
  ]);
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
    if (entry.hasJob && entry.status !== 'error' && !entry.rowless) ahead += 1;
  }
  return ahead;
}

// "Waits for 2 others" while queued, the analyzer's own words while it runs ("Measuring resonance").
function jobCaption(id: string, entry: UploadEntry, state: J.JobRowState): Node[] {
  if (state === 'queued') {
    const ahead = jobsAhead(id);
    return [
      chip({ text: J.stateLabel(state) }),
      ahead
        ? el('span', {
            class: 'va-row__status',
            text: 'Waits for ' + ahead + (ahead === 1 ? ' other' : ' others'),
          })
        : null,
    ].filter((node): node is HTMLElement => node !== null);
  }
  const words = state === 'analyzing' && entry.progress ? entry.progress : J.stateLabel(state);
  return [el('span', { class: 'va-row__status', text: words })];
}

/**
 * A file this page is uploading or analyzing: its state, and while analyzing its bar and Cancel.
 * A Practice take's row opens its panel, the same as a recording's row opens its reading.
 */
export function jobRow(id: string, entry: UploadEntry, ctx: RowContext) {
  const state = jobState(entry);
  const name = F.displayName({ filename: entry.filename });
  const cancel =
    state === 'analyzing' && ctx.onCancel
      ? button({
          label: 'Cancel',
          kind: 'quiet',
          dense: true,
          onPress: () => ctx.onCancel?.(id),
        })
      : null;
  cancel?.setAttribute('aria-label', 'Cancel analyzing ' + name);
  cancel?.classList.add('va-row__end');
  const opens = entry.adopted && ctx.onSelect && !ctx.selecting;
  return listRow(state, { 'data-job-id': id }, [
    opens
      ? el('button', {
          class: 'va-row__main',
          attrs: { type: 'button' },
          on: { click: () => ctx.onSelect?.(id) },
          children: rowText(name, jobCaption(id, entry, state)),
        })
      : el('div', { class: 'va-row__main', children: rowText(name, jobCaption(id, entry, state)) }),
    state === 'analyzing' ? rowProgress(entry.fraction ?? 0) : null,
    cancel,
  ]);
}

/** Updates an upload's row for a progress event, rebuilding it only when its state changes. */
export function patchJobRow(host: HTMLElement, jobId: string, ctx: RowContext) {
  const entry = uploadQueue.jobs.get(jobId);
  const current = [...host.querySelectorAll<HTMLElement>('[data-job-id]')].find(
    (node) => node.getAttribute('data-job-id') === jobId
  );
  if (!entry || !current) return false;
  const state = jobState(entry);
  if (current.getAttribute('data-row-state') !== state) {
    current.replaceWith(jobRow(jobId, entry, ctx));
    return true;
  }
  current.querySelector('.va-row__progress')?.replaceWith(rowProgress(entry.fraction ?? 0));
  const status = current.querySelector('.va-row__status');
  if (status && state === 'analyzing') status.textContent = entry.progress || J.stateLabel(state);
  return true;
}

export function setFailedRowLocked(row: HTMLElement, busy: boolean) {
  for (const button of row.querySelectorAll('button')) {
    setControlLocked(button, busy);
  }
}

/**
 * A failed analysis in its row: Couldn't finish with the reason and Try again while it can help,
 * or Not analyzed with Analyze, and the trash; a file that never reached the server has no job to
 * delete, so it offers Dismiss. In Select mode the row keeps its words and loses its controls.
 */
export function failedRow(job: J.FailedJob, ctx: RowContext, dismiss?: () => void) {
  const name = F.displayName(job);
  const state = J.failedState(job);
  const cancelled = state === 'cancelled';
  const caption: Node[] = cancelled
    ? [document.createTextNode(J.stateLabel(state))]
    : [
        chip({ text: J.stateLabel(state), kind: 'error' }),
        ...J.failureDetails(job, { reason: 'va-row__reason', hint: 'va-row__reason' }),
      ];
  const retry =
    !dismiss && J.canTryAgain(job)
      ? button({
          label: cancelled ? 'Analyze' : J.TRY_AGAIN,
          kind: cancelled ? 'quiet' : 'secondary',
          dense: true,
          onPress: () => ctx.onRetry?.(job.id),
        })
      : null;
  retry?.setAttribute('aria-label', (cancelled ? 'Analyze ' : J.TRY_AGAIN + ' ') + name);
  retry?.classList.add('va-row__retry');
  const end = dismiss
    ? button({ label: 'Dismiss', kind: 'quiet', dense: true, onPress: dismiss })
    : trash(name, (opener) => {
        ctx.onDelete(job.id, { errored: true, opener });
      });
  if (dismiss) end.setAttribute('aria-label', 'Dismiss ' + name);
  end.classList.add('va-row__end');
  const row = listRow(state, { 'data-errored-id': job.id }, [
    el('div', { class: 'va-row__main', children: rowText(name, caption) }),
    ctx.selecting ? null : retry,
    ctx.selecting ? null : end,
  ]);
  setFailedRowLocked(row, !!ctx.busy[job.id]);
  return row;
}

/** The page's failed uploads and analyses that the loaded errored list does not carry yet. */
export function queueFailures(errored: J.FailedJob[]) {
  const listed = new Set(errored.map((e) => e.id));
  const failed: Array<{ job: J.FailedJob; hasJob: boolean }> = [];
  uploadQueue.jobs.forEach((entry, id) => {
    if (entry.status !== 'error' || entry.rowless || listed.has(id)) return;
    failed.push({
      job: { id, filename: entry.filename, error: entry.message, code: entry.code },
      hasJob: entry.hasJob,
    });
  });
  return failed;
}

export function runningJobs() {
  const running: Array<[string, UploadEntry]> = [];
  uploadQueue.jobs.forEach((entry, id) => {
    if (entry.status !== 'error' && !entry.rowless) running.push([id, entry]);
  });
  return running;
}
