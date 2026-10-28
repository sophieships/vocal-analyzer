import { el } from '../shared/dom-helpers';
import { button } from './button';
import { icon } from './icons';

const SAVED_SHOWN_MS = 4000;

export interface SaveStatus {
  root: HTMLElement;
  saving(): void;
  saved(): void;
  /** "Didn't save · Retry", then what is still in effect ("Your band is still 165–255 Hz."). */
  failed(inEffect: string, retry: () => void): void;
  clear(): void;
}

// Save status, beside the control that caused it (SETTINGS.md "Save model"): "Saving…" with a
// spinner, "Saved" with a check that clears after a few seconds, or "Didn't save" with Retry and
// what is still in effect. Announced politely. Event: retry, from the failed state.
export function saveStatus(): SaveStatus {
  const root = el('span', { class: 'va-save', attrs: { role: 'status' } });
  let timer: number | undefined;
  function show(state: string, children: Node[]) {
    window.clearTimeout(timer);
    root.setAttribute('data-state', state);
    root.replaceChildren(...children);
  }
  function clear() { show('idle', []); }
  return {
    root,
    clear,
    saving: () => show('saving', [icon('loader-circle', 16), el('span', { text: 'Saving…' })]),
    saved() {
      show('saved', [icon('check', 16), el('span', { text: 'Saved' })]);
      timer = window.setTimeout(clear, SAVED_SHOWN_MS);
    },
    failed(inEffect, retry) {
      show('failed', [
        el('span', { text: "Didn't save" }), el('span', { text: '·', attrs: { 'aria-hidden': 'true' } }),
        button({ label: 'Retry', kind: 'quiet', dense: true, onPress: retry }),
        el('span', { class: 'va-save__effect', text: inEffect }),
      ]);
    },
  };
}
