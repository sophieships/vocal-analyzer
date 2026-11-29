import assert from 'node:assert/strict';
import test from 'node:test';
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
