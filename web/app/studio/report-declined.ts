import {el} from '../shared/dom-helpers';

export function reportDeclined(askAgain: () => void) {
  const again = el('button', {class: 'btn-ghost rounded-lg px-4 h-9 text-sm mt-3', attrs: {type: 'button'},
    text: 'Ask again', on: {click: askAgain}});
  // "Not now" removed the focused button; keep keyboard focus in the pane.
  queueMicrotask(() => { if (document.activeElement === document.body) again.focus(); });
  return el('section', {
    class: 'text-sm',
    attrs: {role: 'region', 'aria-label': 'Report not opened'},
    style: 'padding:1.5rem 0',
    children: [
      el('p', {class: 'text-fog2', text: 'This report is not open. Showing a saved report needs the analysis runtime, which this browser has not downloaded.'}),
      again,
    ],
  });
}
