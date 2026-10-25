import { device } from './application/bootstrap';
import { audioPrivacy } from './audio-privacy';
import { formatBytes } from './packages/device-logic';
import { el } from './shared/dom-helpers';

// Set when the user agrees, so another action during the download does not ask again.
let agreed = false;
// The runtime size, read once for the questions on screen.
let size: Promise<number> | null = null;
// The questions on screen, one per surface (Home, Practice, Studio): each shows
// its own notice, a surface that asks again gets its pending answer with the
// notice placed again and its agree button naming the latest action, and an
// answer to any of them answers them all.
const waiting = new Map<string, { notice: HTMLElement; answered: Promise<boolean>; resolve: (yes: boolean) => void }>();

/**
 * True when an action may use the analysis runtime without asking: the native build, or the user
 * agreed to the download on this page. Requests nothing.
 */
export function runtimeConsented(): boolean {
  return !device || agreed;
}

/**
 * True when an action may use the analysis runtime without asking and without a download: the
 * native build, the user agreed on this page, or the runtime is installed. Reads only local storage.
 */
export async function runtimeUsableWithoutAsking(): Promise<boolean> {
  if (!device || agreed) return true;
  return (await device()).runtimeInstalled();
}

/**
 * Resolves true when an action that needs the analysis runtime may go ahead: at once in the
 * native build, when the runtime is installed, or after the user agreed on this page. Otherwise
 * `place` puts a disclosure of the download on the page and the promise resolves with the
 * user's answer. Only the runtime manifest, which gives the size, is downloaded before that.
 * `surface` names the page that asks, and `verb` the action in the agree button ("Download and start").
 */
export async function confirmRuntimeDownload(surface: string, place: (notice: HTMLElement) => void, verb: string): Promise<boolean> {
  if (!device || agreed) return true;
  const operations = device;
  size ??= operations().then(context => context.runtimeDownloadSize()).finally(() => { size = null; });
  const bytes = await size;
  if (bytes === 0 || agreed) return true;
  let question = waiting.get(surface);
  if (!question) {
    let resolve!: (yes: boolean) => void;
    const answered = new Promise<boolean>(settle => { resolve = settle; });
    question = { notice: disclosure(bytes, answer), answered, resolve };
    waiting.set(surface, question);
  }
  const agree = question.notice.querySelector('button')!;
  agree.textContent = `Download and ${verb}`;
  place(question.notice);
  agree.focus();
  return question.answered;
}

function answer(yes: boolean): void {
  agreed ||= yes;
  const answered = [...waiting.values()];
  waiting.clear();
  for (const { notice, resolve } of answered) { notice.remove(); resolve(yes); }
}

function disclosure(size: number, answer: (yes: boolean) => void): HTMLElement {
  return el('section', {
    class: 'text-sm leading-relaxed',
    attrs: { role: 'region', 'aria-label': 'Analysis runtime download' },
    style: 'border:1px solid var(--line);border-radius:12px;padding:16px;margin:16px 0;max-width:44rem',
    children: [
      el('p', { children: [
        document.createTextNode('Analyzing your voice needs the analysis runtime: a one-time download of '),
        el('data', { attrs: { value: size }, text: formatBytes(size) }),
        document.createTextNode(' that this browser keeps for later visits and offline use.'),
      ] }),
      el('p', { class: 'mt-2', text: audioPrivacy() }),
      el('p', { class: 'mt-2 text-fog2', text: 'It measures pitch (how high your voice is, in Hz), resonance (formant dispersion '
        + 'in Hz; higher values sound brighter) and expressiveness (how much your pitch moves, in semitones).' }),
      el('div', { class: 'flex items-center flex-wrap gap-3 mt-3', children: [
        el('button', { class: 'btn-amber rounded-lg px-4 h-9 text-sm', attrs: { type: 'button' },
          on: { click: () => answer(true) } }),
        el('button', { class: 'btn-ghost rounded-lg px-4 h-9 text-sm', attrs: { type: 'button' },
          text: 'Not now', on: { click: () => answer(false) } }),
      ] }),
    ],
  });
}
