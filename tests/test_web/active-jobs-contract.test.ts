import assert from 'node:assert/strict';
import test from 'node:test';
import {ApplicationError, validate} from '../../web/app/application/contracts';

test('active job listings require the identity, display name and bounded progress', () => {
  const job = {id: 'take-1', name: 'Free practice', phase: 'analyzing', fraction: 0.65, session_id: 'take-1'};
  assert.doesNotThrow(() => validate('ActiveJobList', {items: [job]}));
  assert.doesNotThrow(() => validate('ActiveJobList', {items: []}));
  for (const field of ['id', 'name', 'phase', 'fraction', 'session_id']) {
    const incomplete: Record<string, unknown> = {...job};
    delete incomplete[field];
    assert.throws(() => validate('ActiveJobList', {items: [incomplete]}), ApplicationError);
  }
  for (const fraction of [-0.1, 1.1]) {
    assert.throws(() => validate('ActiveJobList', {items: [{...job, fraction}]}), ApplicationError);
  }
});
