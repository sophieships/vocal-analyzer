import { device } from './application/bootstrap';
import type { DeviceOperations } from './application/device';
import { browserPrivacyFacts } from './audio-privacy';
import { button } from './components/button';
import { factList } from './components/fact-list';
import { notice } from './components/notice';
import { focusBeforeNoticeRemoval, openSheet } from './components/sheet';
import type { InstallProgress } from './packages/installer';
import { formatByteRange, formatBytes } from './packages/device-logic';
import { isPackageQuotaExceeded } from './packages/errors';
import { el, errorMessage } from './shared/dom-helpers';

// The runtime size, read once for the questions on screen.
let size: Promise<number> | null = null;
// The question on screen, then the download it started, shared by every action that asks meanwhile.
// `notice` is the download's notice, moved by each surface that asks to its own `place`.
interface Pending {
  answered: Promise<boolean>;
  notice: HTMLElement | null;
  place: (notice: HTMLElement) => void;
}
let pending: Pending | null = null;

export class RuntimeDownloadSizeError extends Error {
  constructor(cause: unknown) {
    super("Couldn't get the analyzer's download size. Try again.", { cause });
  }
}

export function analyzerCheckError(error: unknown): string {
  return error instanceof RuntimeDownloadSizeError
    ? error.message
    : "Couldn't check the analyzer: " + errorMessage(error);
}

/**
 * True when an action may use the analysis runtime without asking and without a download: the
 * native build, or the runtime is installed. Reads only local storage, on every call, so a removal
 * in Settings or in another tab counts.
 */
export async function runtimeUsableWithoutAsking(): Promise<boolean> {
  if (!device) return true;
  return (await device()).runtimeInstalled();
}

/**
 * Resolves true when an action that needs the analysis runtime may go ahead: at once in the
 * native build or when the runtime is installed. Otherwise the consent sheet asks (SYSTEM-STATES.md
 * §4); after "Download and continue" `place` puts the download's progress notice on the page and
 * the promise resolves true once the runtime is installed. On a device where an earlier release's
 * runtime is installed the visitor has agreed already, so the update downloads behind the same notice
 * without the sheet. "Not now", in the sheet or on a failed download, resolves false. Only the
 * runtime manifest, which gives the size, is downloaded first. `waitForPrompt` returns undefined
 * when the sheet can open, or a promise to resume the check when the page returns.
 */
export async function confirmRuntimeDownload(
  place: (notice: HTMLElement) => void,
  signal?: AbortSignal,
  waitForPrompt?: () => Promise<void> | undefined
): Promise<boolean> {
  if (signal?.aborted) return false;
  if (!device) return true;
  const opener = document.activeElement instanceof HTMLElement ? document.activeElement : null;
  if (pending) return joined(pending, place);
  const operations = await device();
  if (signal?.aborted) return false;
  size ??= operations
    .runtimeDownloadSize()
    .catch((error: unknown) => {
      throw new RuntimeDownloadSizeError(error);
    })
    .finally(() => {
      size = null;
    });
  const bytes = await size;
  if (signal?.aborted) return false;
  if (bytes === 0) return true;
  if (pending) return joined(pending, place);
  const update = await operations.earlierRuntimeStored();
  // An install can finish while the download size is read.
  const installed = await operations.runtimeInstalled();
  if (signal?.aborted) return false;
  if (installed) return true;
  if (pending) return joined(pending, place);
  const wait = !update && waitForPrompt?.();
  if (wait) {
    await wait;
    // Settings may have installed the analyzer while the reading waited for Recordings.
    return confirmRuntimeDownload(place, signal, waitForPrompt);
  }
  const question: Pending = { answered: Promise.resolve(false), notice: null, place };
  question.answered = ask(operations, bytes, opener, question, update).finally(() => {
    pending = null;
  });
  pending = question;
  return question.answered;
}

function joined(question: Pending, place: (notice: HTMLElement) => void) {
  question.place = place;
  if (question.notice) place(question.notice);
  return question.answered;
}

async function ask(
  operations: DeviceOperations,
  bytes: number,
  opener: HTMLElement | null,
  question: Pending,
  update: boolean
): Promise<boolean> {
  if (!update && !(await consentSheet(bytes, opener))) return false;
  const installed = await download(operations, bytes, (node) => {
    question.notice?.remove();
    question.place(node);
    question.notice = node;
  });
  question.notice?.remove();
  return installed;
}

// The same question on every surface: a bottom sheet on phones, a centered dialog from 640 px.
// Resolves true for Download and continue.
function consentSheet(bytes: number, opener: HTMLElement | null): Promise<boolean> {
  // "To this browser" keeps it apart from installing Vocal Analyzer on the computer.
  const title = 'Download the analyzer to this browser?';
  // The consent shows only in the browser build, so its Privacy fact is that build's.
  const [privacy] = browserPrivacyFacts().facts;
  return new Promise((resolve) => {
    let yes = false;
    const agree = button({
      label: 'Download and continue',
      kind: 'primary',
      onPress: () => {
        yes = true;
        sheet.close();
      },
    });
    const sheet = openSheet({
      label: title,
      opener,
      initialFocus: agree,
      className: 'va-consent va-sheet--dialog',
      anchored: false,
      onClose: () => resolve(yes),
      content: [
        el('h2', { class: 'va-sheet__title', text: title }),
        factList(
          [
            {
              label: 'Size',
              text: formatBytes(bytes) + '; updates download only the parts that change',
            },
            {
              label: 'Kept',
              text: "In this browser, for later visits and offline use, until this site's data is cleared",
            },
            privacy,
            { label: 'For', text: 'Analyzing the takes you save and the files you add' },
          ],
          'va-card va-consent__facts'
        ),
        el('div', {
          class: 'va-sheet__actions',
          children: [
            agree,
            button({ label: 'Not now', kind: 'quiet', onPress: () => sheet.close() }),
          ],
        }),
      ],
    });
  });
}

// Downloads the runtime behind a progress notice. A failure shows where it stopped, with Try
// again, which resumes it, and Not now. Resolves true once installed, false for Not now.
function download(
  operations: DeviceOperations,
  bytes: number,
  show: (node: HTMLElement) => void
): Promise<boolean> {
  return new Promise((resolve) => {
    let last: Pick<InstallProgress, 'receivedBytes' | 'totalBytes'> = {
      receivedBytes: 0,
      totalBytes: bytes,
    };
    const progress = notice({
      kind: 'progress',
      title: 'Downloading the analyzer',
      caption: formatByteRange(0, bytes),
    });
    const caption = progress.querySelector('.va-notice__caption')!;
    const unwatch = operations.watchRuntimeDownload((update) => {
      if (
        update.state !== 'downloading' &&
        update.state !== 'verifying' &&
        update.state !== 'failed'
      )
        return;
      last = update;
      caption.textContent = formatByteRange(update.receivedBytes, update.totalBytes);
    });
    const settle = (installed: boolean) => {
      unwatch();
      resolve(installed);
    };
    const attempt = () => {
      show(progress);
      operations.downloadRuntime().then(
        () => settle(true),
        (error) => {
          console.warn('The analyzer download failed', error);
          const stopped = notice({
            kind: 'error',
            title:
              'The download stopped at ' + formatByteRange(last.receivedBytes, last.totalBytes),
            caption: isPackageQuotaExceeded(error)
              ? 'This browser has no room for the analyzer. Free some space, then try again.'
              : 'Check the connection, then try again.',
            actions: [
              { label: 'Try again', onPress: attempt },
              {
                label: 'Not now',
                kind: 'quiet',
                onPress: () => {
                  focusBeforeNoticeRemoval(stopped);
                  settle(false);
                },
              },
            ],
          });
          const lost =
            !document.activeElement ||
            document.activeElement === document.body ||
            !document.activeElement.isConnected;
          show(stopped);
          if (lost) stopped.querySelector('button')!.focus();
        }
      );
    };
    attempt();
  });
}
