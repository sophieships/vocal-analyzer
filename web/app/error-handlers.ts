import { ApplicationError } from './application/contracts';
import { showAppError } from './components/app-error-notice';
import { APP_CANCELED } from './shared/cancellation';

function showUnhandledFailure(error: unknown) {
  if (error === APP_CANCELED) return;
  const code = error instanceof ApplicationError ? error.code : 'UNEXPECTED_ERROR';
  showAppError('Something went wrong', 'Error code ' + code);
}

window.onerror = (_message, _source, _line, _column, error: unknown) => showUnhandledFailure(error);
window.onunhandledrejection = (event) => showUnhandledFailure(event.reason);
