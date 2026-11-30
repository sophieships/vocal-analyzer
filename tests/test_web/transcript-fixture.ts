import type { Contracts } from '../../web/app/application/contracts';
import type { RowWord } from '../../web/app/studio/transcript-rows-logic';
import { applyFixtureOverrides } from './fixture-overrides';

type EditedTranscript = Contracts['EditedTranscript'];

export function makeRowWord<K extends keyof RowWord>(overrides?: Pick<RowWord, K>): RowWord {
  return applyFixtureOverrides<RowWord>(
    {
      text: 'w',
      start: 0,
      end: 1,
      outside: null,
      changed: false,
      unsure: false,
      joins_previous: false,
    },
    overrides
  );
}

export function makeEditedTranscript<K extends keyof EditedTranscript>(
  overrides?: Pick<EditedTranscript, K>
): EditedTranscript {
  return applyFixtureOverrides<EditedTranscript>(
    {
      schema: 1,
      edited_at: '2026-11-01T10:00:00+00:00',
      consumed_by: null,
      whisper_words: [
        { text: 'hello', start: 0, end: 0.5 },
        { text: 'world', start: 0.6, end: 1 },
      ],
      words: [
        { text: 'hello', start: 0, end: 0.5, changed: false },
        { text: 'there', start: 0.6, end: 1, changed: true },
      ],
    },
    overrides
  );
}
