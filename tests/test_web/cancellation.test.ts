import assert from 'node:assert/strict';
import test from 'node:test';
import { combineAbortSignals } from '../../web/app/shared/cancellation';

test('combined signals keep the first abort reason', () => {
  const caller = new AbortController();
  const deadline = new AbortController();
  const combined = combineAbortSignals(caller.signal, deadline.signal);

  deadline.abort(new DOMException('The deadline expired.', 'TimeoutError'));
  caller.abort();
  assert.throws(() => combined.signal.throwIfAborted(), {
    name: 'TimeoutError',
    message: 'The deadline expired.',
  });

  const alreadyCanceled = combineAbortSignals(caller.signal, deadline.signal);
  assert.throws(() => alreadyCanceled.signal.throwIfAborted(), { name: 'AbortError' });
});

test('disposing combined signals disconnects them from later aborts', () => {
  const caller = new AbortController();
  const deadline = new AbortController();
  const combined = combineAbortSignals(caller.signal, deadline.signal);

  combined.dispose();
  caller.abort();
  deadline.abort();
  assert.equal(combined.signal.aborted, false);
});
