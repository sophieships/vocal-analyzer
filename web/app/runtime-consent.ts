import { device } from './application/bootstrap';
import type { DeviceOperations } from './application/device';
import { browserPrivacyFacts } from './audio-privacy';
import { button } from './components/button';
import { factList } from './components/fact-list';
import { notice } from './components/notice';
import { openSheet } from './components/sheet';
import type { InstallProgress } from './packages/installer';
import { formatByteRange, formatBytes } from './packages/device-logic';
import { el } from './shared/dom-helpers';

// Set once the runtime downloaded after the user agreed on this page.
let agreed = false;
// The runtime size, read once for the questions on screen.
let size: Promise<number> | null = null;
// The question on screen, then the download it started, shared by every action that asks meanwhile.
// `notice` is the download's notice, moved by each surface that asks to its own `place`.
interface Pending { answered: Promise<boolean>; notice: HTMLElement | null; place: (notice: HTMLElement) => void }
let pending: Pending | null = null;

/**
 * True when an action may use the analysis runtime without asking: the native build, or the user
 * agreed to the download on this page and it finished. Requests nothing.
 */
export function runtimeConsented(): boolean {
  return !device || agreed;
}

/**
 * True when an action may use the analysis runtime without asking and without a download: the
 * native build, the download finished on this page, or the runtime is installed. Reads only local storage.
 */
export async function runtimeUsableWithoutAsking(): Promise<boolean> {
  if (!device || agreed) return true;
  return (await device()).runtimeInstalled();
}

/**
 * Resolves true when an action that needs the analysis runtime may go ahead: at once in the
 * native build or when the runtime is installed. Otherwise the consent sheet asks (SYSTEM-STATES.md
 * §4); after "Download and continue" `place` puts the download's progress notice on the page and
 * the promise resolves true once the runtime is installed. "Not now", in the sheet or on a failed
 * download, resolves false. Only the runtime manifest, which gives the size, is downloaded first.
 */
export async function confirmRuntimeDownload(place: (notice: HTMLElement) => void): Promise<boolean> {
  if (!device || agreed) return true;
  const opener = document.activeElement instanceof HTMLElement ? document.activeElement : null;
  if (pending) return joined(pending, place);
  const operations = await device();
  size ??= operations.runtimeDownloadSize().finally(() => { size = null; });
  const bytes = await size;
  if (bytes === 0 || agreed) return true;
  if (pending) return joined(pending, place);
  const question: Pending = { answered: Promise.resolve(false), notice: null, place };
  question.answered = ask(operations, bytes, opener, question).finally(() => { pending = null; });
  pending = question;
  return question.answered;
}

function joined(question: Pending, place: (notice: HTMLElement) => void) {
  question.place = place;
  if (question.notice) place(question.notice);
  return question.answered;
}

async function ask(operations: DeviceOperations, bytes: number, opener: HTMLElement | null, question: Pending): Promise<boolean> {
  if (!await consentSheet(bytes, opener)) return false;
  agreed = await download(operations, bytes, node => {
    question.notice?.remove();
    question.place(node);
    question.notice = node;
  });
  question.notice?.remove();
  return agreed;
}

// The same sheet on every surface. Resolves true for Download and continue.
function consentSheet(bytes: number, opener: HTMLElement | null): Promise<boolean> {
  const title = 'Download the analyzer once?';
  // The consent shows only in the browser build, so it lists that build's facts.
  const [privacy, kept] = browserPrivacyFacts().facts;
  return new Promise(resolve => {
    let yes = false;
    const agree = button({ label: 'Download and continue', kind: 'primary', onPress: () => { yes = true; sheet.close(); } });
    const sheet = openSheet({ label: title, opener, initialFocus: agree, className: 'va-consent', onClose: () => resolve(yes),
      content: [
        el('h2', { class: 'va-sheet__title', text: title }),
        el('p', { class: 'va-sheet__body', text: 'Practice and analysis run in this browser, so they need this one download first.' }),
        factList([
          { label: 'Size', text: formatBytes(bytes) + ', once' },
          kept, privacy,
          { label: 'For', text: 'Measuring pitch, resonance and expressiveness' },
        ], 'va-card va-consent__facts'),
        el('div', { class: 'va-sheet__actions', children: [agree, button({ label: 'Not now', kind: 'quiet', onPress: () => sheet.close() })] }),
      ] });
  });
}

// Downloads the runtime behind a progress notice. A failure shows where it stopped, with Try
// again, which resumes it, and Not now. Resolves true once installed, false for Not now.
function download(operations: DeviceOperations, bytes: number, show: (node: HTMLElement) => void): Promise<boolean> {
  return new Promise(resolve => {
    let last: Pick<InstallProgress, 'receivedBytes' | 'totalBytes'> = { receivedBytes: 0, totalBytes: bytes };
    const progress = notice({ kind: 'progress', title: 'Downloading the analyzer', caption: formatByteRange(0, bytes) });
    const caption = progress.querySelector('.va-notice__caption')!;
    const unwatch = operations.watchRuntimeDownload(update => {
      if (update.state !== 'downloading' && update.state !== 'verifying' && update.state !== 'failed') return;
      last = update;
      caption.textContent = formatByteRange(update.receivedBytes, update.totalBytes);
    });
    const settle = (installed: boolean) => { unwatch(); resolve(installed); };
    const attempt = () => {
      show(progress);
      operations.downloadRuntime().then(() => settle(true), error => {
        console.warn('The analysis runtime download failed', error);
        const stopped = notice({ kind: 'error', title: 'The download stopped at ' + formatByteRange(last.receivedBytes, last.totalBytes),
          caption: 'Check the connection, then try again.',
          actions: [{ label: 'Try again', onPress: attempt }, { label: 'Not now', kind: 'quiet', onPress: () => settle(false) }] });
        const lost = !document.activeElement || document.activeElement === document.body || !document.activeElement.isConnected;
        show(stopped);
        if (lost) stopped.querySelector('button')!.focus();
      });
    };
    attempt();
  });
}
