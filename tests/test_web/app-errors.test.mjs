import assert from 'node:assert/strict';
import test from 'node:test';
import { bootAppShell } from '../web_golden/app-shell.mjs';
import { boot, FakeServer } from '../web_golden/studio_app_harness.mjs';

function rejectOnWindow(window, reason) {
  const event = new window.Event('unhandledrejection');
  Object.defineProperty(event, 'reason', { value: reason });
  window.dispatchEvent(event);
}

test('leaving an app effect is silent while an IndexedDB AbortError shows an alert', async (t) => {
  const { window, doc } = await boot(new FakeServer({ items: [] }));
  t.after(() => window.close());
  const machine = window.vaTestModules.createMachine({
    initial: 'reading',
    step: (_state, event) => event,
    scopes: state => state === 'reading' ? ['reading'] : [],
    enter(_state, _scope, { signal }) {
      signal.addEventListener('abort', () => rejectOnWindow(window, signal.reason), { once: true });
    },
  });

  machine.dispatch('away');
  assert.equal(doc.querySelector('[role="alert"]'), null);
  rejectOnWindow(window, new window.DOMException('The transaction was aborted.', 'AbortError'));
  assert.equal(doc.querySelector('[role="alert"] .va-notice__caption')?.textContent, 'Error code UNEXPECTED_ERROR');
});

test('window errors and Recordings problems replace each other and leave job notices in place', async (t) => {
  const { window, doc } = await boot(new FakeServer({ items: [] }));
  t.after(() => window.close());
  const recordings = window.vaTestModules.studioNotices(doc.getElementById('studio-notices'), {});
  const alerts = () => [...doc.querySelectorAll('[role="alert"] .va-notice__title')].map(node => node.textContent);

  recordings.problem("Couldn't delete the recording", 'Disk is full');
  assert.deepEqual(alerts(), ["Couldn't delete the recording"]);
  rejectOnWindow(window, new window.Error('Unexpected failure'));
  recordings.follow('take.wav', 'Transcribing the recording…', { cancellable: false });
  assert.deepEqual(alerts(), ['Something went wrong']);
  assert.equal(doc.querySelector('#studio-notices > :first-child .va-notice__title')?.textContent, 'Something went wrong');

  recordings.problem("Couldn't play the recording", 'Device unavailable');
  assert.deepEqual(alerts(), ["Couldn't play the recording"]);
  doc.querySelector('[role="alert"] button').click();
  assert.deepEqual(alerts(), []);
  assert.equal(doc.querySelector('#studio-notices .va-notice__caption')?.textContent, 'Transcribing the recording…');
});

test('a synchronous failure while importing the shell shows an alert at the top of the page', async (t) => {
  const { window } = await bootAppShell({ beforeParse(window) {
    window.addEventListener('error', event => event.preventDefault());
    const prepend = window.HTMLBodyElement.prototype.prepend;
    window.HTMLBodyElement.prototype.prepend = function () {
      window.HTMLBodyElement.prototype.prepend = prepend;
      throw new window.Error('Shell initialization failed');
    };
  } });
  t.after(() => window.close());
  const first = window.document.body.firstElementChild;
  assert.equal(first?.querySelector('[role="alert"] .va-notice__caption')?.textContent, 'Error code UNEXPECTED_ERROR');
});

test('window error and unhandledrejection both show the application code in one alert', async (t) => {
  const { window, doc } = await boot(new FakeServer({ items: [] }), {}, 'settings');
  t.after(() => window.close());
  const { ApplicationError } = window.vaTestModules;
  const captions = () => [...doc.querySelectorAll('[role="alert"] .va-notice__caption')].map(node => node.textContent);

  window.dispatchEvent(new window.ErrorEvent('error', {
    error: new ApplicationError('STORAGE_UNAVAILABLE', 'Storage could not open.'),
  }));
  assert.deepEqual(captions(), ['Error code STORAGE_UNAVAILABLE']);

  rejectOnWindow(window, new ApplicationError('NETWORK_ERROR', 'The server could not be reached.'));
  assert.deepEqual(captions(), ['Error code NETWORK_ERROR']);
});
