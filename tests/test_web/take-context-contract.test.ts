import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { ApplicationError, validate } from '../../web/app/application/contracts';
import { practiceRecord } from './practice-record-fixture';

test('take context is a standalone contract and rejects nested unknown fields', () => {
  const context = JSON.parse(readFileSync('tests/fixtures/web/take_context.json', 'utf8'));
  assert.doesNotThrow(() => validate('TakeContext', context));
  context.feedback.extra = { start_s: NaN };
  for (const name of ['TakeContext', 'PracticeRecordCreate', 'PracticeRecord'] as const) {
    const payload =
      name === 'TakeContext'
        ? context
        : name === 'PracticeRecordCreate'
          ? { duration_seconds: 5, context }
          : { ...practiceRecord('invalid'), context };
    assert.throws(() => validate(name, payload), ApplicationError);
  }
});

test('take context rejects a record id that is neither a lowercase UUID nor a stored 12-hex id, a negative interval and an out-of-range chain step', () => {
  const context = JSON.parse(readFileSync('tests/fixtures/web/take_context.json', 'utf8'));
  for (const record_id of ['', 'take-1', '0F6C7E2A-3B1D-4C5E-9A8B-7D6E5F4A3B2C', '0123456789abc'])
    assert.throws(() => validate('TakeContext', { ...context, record_id }), ApplicationError);
  assert.throws(
    () =>
      validate('TakeContext', {
        ...context,
        target: { ...context.target, anchor_source_record_id: 'take-1' },
      }),
    ApplicationError
  );
  assert.doesNotThrow(() =>
    validate('TakeContext', {
      ...context,
      record_id: '0123456789ab',
      target: { ...context.target, anchor_source_record_id: '0123456789ab' },
    })
  );
  assert.throws(
    () => validate('TakeContext', { ...context, supplied: { ...context.supplied, chain_step: 6 } }),
    ApplicationError
  );
  const feedback = {
    ...context.feedback,
    intervals: [{ ...context.feedback.intervals[0], start_s: -1 }],
  };
  assert.throws(() => validate('TakeContext', { ...context, feedback }), ApplicationError);
});

test('free practice context validates without an exercise or score method', () => {
  const context = JSON.parse(readFileSync('tests/fixtures/web/take_context_free.json', 'utf8'));
  assert.doesNotThrow(() => validate('TakeContext', context));
});

test('take context requires an ISO timestamp with an offset', () => {
  const context = JSON.parse(readFileSync('tests/fixtures/web/take_context.json', 'utf8'));
  for (const started_at of [
    'yesterday',
    '2026-10-19T10:00:00',
    '2026-10-19 10:00:00+07:00',
    '20261019T100000+0700',
    '2026-10-19T10:00:00+07',
    '2026-10-19T10:00+07:00',
  ]) {
    assert.throws(() => validate('TakeContext', { ...context, started_at }), ApplicationError);
  }
  for (const started_at of ['2026-10-19T10:00:00Z', '2026-10-19T10:00:00.123+05:30']) {
    assert.doesNotThrow(() => validate('TakeContext', { ...context, started_at }));
  }
});
