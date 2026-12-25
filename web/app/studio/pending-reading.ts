import { application } from '../application/bootstrap';
import { PLACEHOLDER } from '../components/live-gauge';
import { notice, setNoticeProgress } from '../components/notice';
import { statCell } from '../components/stat-cell';
import { canTryAgain, failureReason, stateLabel, TRY_AGAIN } from '../job-rows';
import { clock } from '../recordings-format';
import { el } from '../shared/dom-helpers';
import { uploadQueue } from '../upload-queue';
import { showReadingBack } from './reading';
import { jobStepText } from './studio-notices';

/*
 * A Practice take's panel while its analysis runs (STUDIO.md, Reading): in the reading's place,
 * the analysis's progress, then the take's pitch and time in band from its practice record, and
 * placeholders for resonance and expressiveness. When the analysis finishes the reading opens in
 * its place; when it fails, the panel shows the failure with Try again and the Practice numbers.
 */

interface PendingReadingHost {
  /** Shows the panel in the reading's place. */
  show(node: HTMLElement): void;
  /** Try again on the failed take, the same as its row's; `name` names it when the list does not. */
  retry(id: string, name: string): unknown;
}

interface Failure {
  name: string;
  code: string;
  message?: string;
}

const STILL_RUNNING = 'From Practice. The full analysis replaces these when it finishes.';

// The take's pitch and time in band, worked out live in Practice and kept in its practice record.
// With no band, or an exercise that scores no share, the record has no time inside; the take's length
// stands in its place.
async function practiceNumbers(id: string, caption: string): Promise<HTMLElement[]> {
  const records = await application.listPracticeRecords();
  const record = records.items.find((item) => item.session_id === id);
  if (!record) return [];
  const { median_pitch_hz: pitch, percent_in_target: inBand } = record;
  return [
    el('div', {
      class: 'va-pending__stats',
      children: [
        statCell({
          label: 'Pitch',
          metric: 'pitch',
          value: pitch == null ? '—' : Math.round(pitch) + ' Hz',
          caption: 'median of the take',
        }),
        inBand == null
          ? statCell({
              label: 'Length',
              value: clock(record.duration_seconds) ?? '0:00',
              caption: 'the whole take',
            })
          : statCell({
              label: 'Time in ' + (record.exercise_id ? 'the target' : 'your band'),
              value: Math.round(inBand) + '%',
              caption: 'of voiced time',
            }),
      ],
    }),
    el('p', { class: 'va-caption', text: caption }),
  ];
}

const measuring = () =>
  el('div', {
    class: 'va-pending__stats',
    children: [
      statCell({
        label: 'Resonance',
        metric: 'resonance',
        value: PLACEHOLDER,
        caption: 'measured by the full analysis',
        placeholder: true,
      }),
      statCell({
        label: 'Expressiveness',
        value: PLACEHOLDER,
        caption: 'measured by the full analysis',
        placeholder: true,
      }),
    ],
  });

export function pendingReading(host: PendingReadingHost) {
  // Each adopted take's failure, kept after the server lists it and the queue lets its entry go.
  const failures = new Map<string, Failure>();
  uploadQueue.subscribe((event) => {
    if (event.type === 'failed' && uploadQueue.isAdopted(event.id)) {
      const entry = uploadQueue.jobs.get(event.id);
      failures.set(event.id, {
        name: entry?.filename ?? event.name,
        code: entry?.code ?? '',
        message: entry?.message,
      });
    }
  });

  function failedNotice(id: string, failure: Failure) {
    return notice({
      kind: 'error',
      title: stateLabel('failed') + ' ' + failure.name,
      caption: failureReason({ error: failure.message }),
      actions: canTryAgain({ code: failure.code })
        ? [{ label: TRY_AGAIN, onPress: () => host.retry(id, failure.name) }]
        : [],
    });
  }

  function render(
    id: string,
    name: string,
    top: HTMLElement,
    rest: HTMLElement[],
    caption: string
  ) {
    const panel = el('section', {
      class: 'va-pending',
      attrs: { 'aria-label': name },
      children: [top, ...rest],
    });
    host.show(panel);
    showReadingBack();
    const anchor = rest[0] ?? null;
    practiceNumbers(id, caption).then(
      (nodes) => {
        if (anchor) anchor.before(...nodes);
        else panel.append(...nodes);
      },
      (error) => {
        console.warn(
          "The Practice take's numbers did not load; its panel shows the analysis alone.",
          error
        );
      }
    );
  }

  const running = (id: string) => {
    const entry = uploadQueue.jobs.get(id);
    return entry?.adopted && entry.status !== 'error' ? entry : null;
  };

  // Draws the take's panel: its progress while it runs, else its failure. Returns the progress
  // notice, or null for a failure.
  function draw(id: string): HTMLElement | null {
    const entry = running(id);
    if (entry) {
      const progress = notice({
        kind: 'progress',
        title: 'Analyzing ' + entry.filename,
        caption: jobStepText(entry.phase ?? 'queued'),
        fraction: entry.fraction ?? 0,
      });
      render(id, entry.filename, progress, [measuring()], STILL_RUNNING);
      return progress;
    }
    const failure = failures.get(id);
    if (failure) render(id, failure.name, failedNotice(id, failure), [], 'From Practice.');
    return null;
  }

  return {
    /** True when `id` is a Practice take still analyzing or failed, whose panel stands in for its reading. */
    has: (id: string) => running(id) !== null || (failures.has(id) && uploadQueue.isAdopted(id)),
    /** Shows `id`'s panel until `signal` aborts; `reopen` runs when its analysis finishes. */
    show(id: string, signal: AbortSignal, reopen: () => void) {
      let progress = draw(id);
      const stop = uploadQueue.subscribe((event) => {
        const entry = uploadQueue.jobs.get(id);
        // Try again re-adopts the take: its panel follows the new run.
        if (event.type === 'changed' || event.type === 'retried') {
          if (!progress && entry && entry.status !== 'error') {
            failures.delete(id);
            progress = draw(id);
          }
          return;
        }
        if (event.id !== id) return;
        if (event.type === 'progress' && entry && progress) {
          setNoticeProgress(progress, entry.fraction ?? 0, jobStepText(entry.phase ?? 'analyzing'));
        } else if (event.type === 'done') {
          reopen();
        } else if (event.type === 'failed') {
          progress = draw(id);
        }
      });
      signal.addEventListener('abort', stop, { once: true });
    },
  };
}
