import './shell';
import './practice/pitch-target';
import './practice/vowel-chains';
import './practice/resonance-snapshot';
import './practice';
import './progress';
import './settings';
import { startFirstRun } from './first-run';
import './studio/app';
import './take-recovery';
import { ApplicationError } from './application/contracts';
import { notice } from './components/notice';
import { el } from './shared/dom-helpers';
import { APP_CANCELED } from './shared/cancellation';

const failureSlot = el('div', { class: 'va-app-notice' });

function showUnhandledFailure(error: unknown) {
  if (error === APP_CANCELED) return;
  const code = error instanceof ApplicationError ? error.code : 'UNEXPECTED_ERROR';
  failureSlot.replaceChildren(notice({
    kind: 'error',
    title: 'Something went wrong',
    caption: 'Error code ' + code,
    actions: [{ label: 'Dismiss', kind: 'quiet', onPress: () => failureSlot.remove() }],
  }));
  const setup = document.querySelector('.va-first-run__body');
  if (setup) setup.prepend(failureSlot);
  else document.querySelector('body > header')!.after(failureSlot);
}

window.onerror = (_message, _source, _line, _column, error: unknown) => showUnhandledFailure(error);
window.onunhandledrejection = (event) => showUnhandledFailure(event.reason);

void startFirstRun();
