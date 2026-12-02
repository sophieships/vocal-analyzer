import { ApplicationError, type Contracts, type ErrorInfo } from '../application/contracts';
import type { DeviceOperations } from '../application/device';
import { showAppError } from '../components/app-error-notice';
import { emptyState } from '../components/empty-state';
import { notice } from '../components/notice';
import { focusBeforeNoticeRemoval, placeSheetNotice } from '../components/sheet';
import { skeleton } from '../components/skeleton';
import { failedState, jobFailure, stateLabel, TRY_AGAIN } from '../job-rows';
import { showRuntimeDownload } from '../runtime-download';
import { button } from '../components/button';
import { setControlLocked } from '../shared/control-lock';
import { el, errorMessage, triggerDownload } from '../shared/dom-helpers';

/**
 * The Studio's notices and reading states (SYSTEM-STATES.md §2, READING-STATES.md): one notice per
 * subject at the top of the content column, errors first. The job this page follows (an upload,
 * a retry, a re-analysis) is one notice updated in place from saving to analyzing, and it becomes
 * "Couldn't finish <name>" when the job fails. Job phases and error codes are mapped to sentences
 * here, so neither reaches the screen.
 */

const PROGRESS: Record<string, string> = {
  queued: 'Waiting for the analyzer to start…',
  loading: 'Starting the analyzer…',
  transcribing: 'Transcribing the recording…',
  analyzing: 'Analyzing the recording…',
};

export function jobProgressText(progress: Pick<Contracts['JobProgress'], 'phase'>): string {
  return PROGRESS[progress.phase] ?? PROGRESS.analyzing;
}

// The analysis's steps as SYSTEM-STATES.md counts them ("phase, step n of 4"); the fourth is done,
// which a finished notice or the reading shows.
const STEPS: Record<string, [words: string, step: number]> = {
  queued: ['Waiting for the analyzer', 1],
  loading: ['Starting the analyzer', 1],
  transcribing: ['Transcribing', 2],
  analyzing: ['Analyzing', 3],
};

/** "Transcribing, step 2 of 4". */
export function jobStepText(phase: string): string {
  const [words, step] = STEPS[phase] ?? STEPS.analyzing;
  return words + ', step ' + step + ' of 4';
}

type Subject = 'files' | 'job' | 'reading';
const RANK: Record<string, number> = { error: 0, offline: 0, progress: 1, warning: 2 };
const COUNTS = ['', 'One', 'Two', 'Three', 'Four', 'Five'];

interface JobActions {
  retry(jobId: string, name: string): void;
  remove(jobId: string, name: string): void;
  cancel(this: void): void;
}

/** Moves focus to `target` when the focused control left the screen with what it belonged to. */
function focusIfLost(target: HTMLElement | null) {
  const active = document.activeElement;
  if (
    !target ||
    (active &&
      active !== document.body &&
      active.isConnected &&
      !active.closest('[hidden], .hidden'))
  )
    return;
  target.focus();
}

/** A notice's or Empty state's primary action, or its title made focusable when it has none. */
function focusTarget(node: HTMLElement) {
  const action = node.querySelector<HTMLElement>('.va-notice__actions button, .va-empty button');
  if (action) return action;
  const title = node.querySelector<HTMLElement>('.va-notice__title, .va-empty__title');
  title?.setAttribute('tabindex', '-1');
  return title;
}

export function studioNotices(slot: HTMLElement, actions: JobActions) {
  const shown = new Map<Subject, HTMLElement>();
  // The followed job's notice while it runs, with its caption, and the runtime download line.
  let job: {
    node: HTMLElement;
    name: string;
    caption: string;
    cancel: HTMLButtonElement | null;
  } | null = null;
  let download = '';

  function insert(node: HTMLElement) {
    slot.prepend(node);
    // Errors first, then progress, then warnings, newest first within each kind.
    const rank = (n: Element) =>
      RANK[[...n.classList].find((c) => c.startsWith('va-notice--'))?.slice(11) ?? ''] ?? 3;
    [...slot.children]
      .sort((a, b) => rank(a) - rank(b))
      .forEach((n, i) => {
        if (slot.children[i] !== n) slot.insertBefore(n, slot.children[i] ?? null);
      });
  }

  function place(node: HTMLElement) {
    insert(node);
    placeSheetNotice(node, insert);
  }

  function put(subject: Subject, node: HTMLElement | null, focus = false) {
    const previous = shown.get(subject);
    if (previous && !node) focusBeforeNoticeRemoval(previous);
    previous?.remove();
    if (subject === 'job' && job?.node !== node) job = null;
    shown.delete(subject);
    if (!node) return;
    shown.set(subject, node);
    place(node);
    if (focus) focusIfLost(focusTarget(node));
  }

  // A download the followed job started reads in its caption; one the consent started has its own
  // notice (runtime-consent.ts).
  function showCaption() {
    const caption = job?.node.querySelector('.va-notice__caption');
    if (caption && job) caption.textContent = download || job.caption;
  }

  /** An error about the app or library, with Dismiss; it stays until dismissed or replaced. */
  function problem(title: string, caption: string) {
    put('files', null);
    focusIfLost(focusTarget(showAppError(title, caption)));
  }

  return {
    place,
    problem,
    /** A note about the person's files (one that was skipped), with Dismiss. */
    warn(title: string, caption: string) {
      put(
        'files',
        notice({
          kind: 'warning',
          title,
          caption,
          actions: [{ label: 'Dismiss', kind: 'quiet', onPress: () => put('files', null) }],
        })
      );
    },
    /** Follows a job: "Analyzing take" (or `verb`), its step as the caption, and Cancel where this page can stop it. */
    follow(name: string, caption: string, options: { verb?: string; cancellable: boolean }) {
      const node = notice({
        kind: 'progress',
        title: (options.verb ?? 'Analyzing') + ' ' + name,
        caption,
        actions: options.cancellable
          ? [{ label: 'Cancel', kind: 'quiet', onPress: actions.cancel }]
          : [],
      });
      put('job', node);
      job = { node, name, caption, cancel: node.querySelector('.va-notice__actions button') };
      showCaption();
      return node;
    },
    /** The followed job's step: a phase, or a sentence such as "Connection interrupted. Reconnecting…". */
    step(progress: Pick<Contracts['JobProgress'], 'phase'> | string) {
      if (!job) return;
      job.caption = typeof progress === 'string' ? progress : jobProgressText(progress);
      showCaption();
    },
    setCancelBusy(busy: boolean) {
      if (job?.cancel) setControlLocked(job.cancel, busy);
    },
    /** The followed job finished, or the page stopped following it; with `node`, only while that job's notice shows. */
    done(node?: HTMLElement) {
      if (job && (!node || job.node === node)) put('job', null);
    },
    /**
     * The followed job failed: "Couldn't finish <name>" with the reason, Try again where retrying
     * can succeed, and Delete. A job the person cancelled is a warning.
     */
    failed(jobId: string, error: Pick<ErrorInfo, 'code'> | undefined) {
      const name = job?.name ?? 'the recording';
      const failure = jobFailure(error);
      const cancelled = failedState({ code: error?.code }) === 'cancelled';
      put(
        'job',
        notice({
          kind: cancelled ? 'warning' : 'error',
          title: (cancelled ? 'Stopped analyzing' : stateLabel('failed')) + ' ' + name,
          caption: failure.text,
          actions: [
            ...(failure.retryable
              ? [
                  {
                    label: TRY_AGAIN,
                    onPress: () => {
                      put('job', null);
                      actions.retry(jobId, name);
                    },
                  },
                ]
              : []),
            {
              label: 'Delete',
              onPress: () => {
                put('job', null);
                actions.remove(jobId, name);
              },
            },
          ],
        }),
        true
      );
    },
    /**
     * The open reading did not load. A recording that is not there is an Empty state, returned to
     * stand in for the reading; offline and other failures are notices with Try again.
     */
    unopened(
      error: unknown,
      name: string,
      retry: () => void,
      library: () => void
    ): HTMLElement | null {
      if (error instanceof ApplicationError && error.status === 404) {
        put('reading', null);
        const node = emptyState({
          title: "This recording isn't in your library",
          body: "Its link names a recording that isn't saved here.",
          action: { label: 'Recordings', onPress: library },
        });
        queueMicrotask(() => focusIfLost(focusTarget(node)));
        return node;
      }
      const again = [
        {
          label: TRY_AGAIN,
          onPress: () => {
            put('reading', null);
            retry();
          },
        },
      ];
      put(
        'reading',
        navigator.onLine === false
          ? notice({
              kind: 'offline',
              title: "You're offline",
              caption: name + ' opens when the connection is back.',
              actions: again,
            })
          : notice({
              kind: 'error',
              title: "Couldn't open " + name,
              caption: errorMessage(error),
              actions: again,
            }),
        true
      );
      return null;
    },
    /** Compare refused because one of the two entries holds an analysis an older version saved. */
    olderComparison(name: string) {
      problem(
        "Couldn't open the comparison",
        name + " was analyzed by an older version of Vocal Analyzer and can't be shown."
      );
    },
    /**
     * A saved entry whose analysis an older version saved in a form Studio can't read (its result is
     * null): an Empty state, returned to stand in for the reading, that says so and offers Delete.
     */
    unanalyzed(hasAudio: boolean, remove: () => void): HTMLElement {
      put('reading', null);
      const older =
        "This recording's analysis was saved by an older version of Vocal Analyzer and can't be shown.";
      const node = emptyState({
        title: 'Saved by an older version',
        body: hasAudio ? older : older + " Its audio wasn't kept.",
        action: { label: 'Delete recording', onPress: remove },
      });
      queueMicrotask(() => focusIfLost(focusTarget(node)));
      return node;
    },
    /** Parts of the open reading that did not draw, as one warning with a line per part. */
    missingParts(lines: string[]) {
      put(
        'reading',
        lines.length
          ? notice({
              kind: 'warning',
              title:
                lines.length === 1
                  ? 'Part of this reading is missing'
                  : (COUNTS[lines.length] ?? lines.length) + ' parts of this reading are missing',
              body: el('ul', { children: lines.map((line) => el('li', { text: line })) }),
            })
          : null
      );
    },
    /** Clears the open reading's notice when another reading opens or the reading closes. */
    clearReading() {
      put('reading', null);
    },
    /** Shows the analysis runtime download in the followed job's caption. */
    followRuntimeDownload(operations: Pick<DeviceOperations, 'watchRuntimeDownload'>) {
      return showRuntimeDownload(operations, {
        get textContent() {
          return download;
        },
        set textContent(value: string) {
          download = value ?? '';
          showCaption();
        },
      });
    },
  };
}

/** The reading while it loads: the static skeleton of its top. */
export function readingSkeleton(name: string) {
  return skeleton({
    shapes: ['standing', 'standing', 'standing', 'chart'],
    label: 'Loading ' + name,
  });
}

/**
 * The reading after "Not now": it opens once the analyzer is downloaded. With the recording's
 * audio, Play and Download still work in the notice's body.
 */
export function readingDeclined(
  askAgain: () => void,
  recording?: { url: string; filename: string }
) {
  const node = notice({
    kind: 'warning',
    title: 'This reading opens with the analyzer',
    caption: 'The analyzer downloads into this browser and stays there for later visits.',
    actions: [{ label: 'Download and open', onPress: askAgain }],
    body: recording ? recordingControls(recording) : null,
  });
  // It answers the user's Not now, so focus moves to it even from the library row that asked.
  queueMicrotask(() => focusTarget(node)?.focus());
  return node;
}

function recordingControls(recording: { url: string; filename: string }) {
  const audio = el('audio', { attrs: { src: recording.url, preload: 'none' } });
  const play = button({
    label: 'Play',
    kind: 'secondary',
    dense: true,
    onPress: () => {
      if (audio.paused)
        void audio.play().catch((error) => console.warn('The recording could not play', error));
      else audio.pause();
    },
  });
  audio.addEventListener('play', () => {
    play.textContent = 'Pause';
  });
  audio.addEventListener('pause', () => {
    play.textContent = 'Play';
  });
  const download = button({
    label: 'Download',
    kind: 'secondary',
    dense: true,
    onPress: () => triggerDownload(recording.url, recording.filename),
  });
  return el('div', { class: 'va-notice__controls', children: [play, download, audio] });
}
