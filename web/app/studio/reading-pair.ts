import type { Contracts } from '../application/contracts';
import { STANDARD_PASSAGE_ID } from '../practice/segments-logic';

type Recording = { record_id?: string | null };
type PracticeRecord = Pick<Contracts['PracticeRecord'], 'id'> &
  Partial<Contracts['PracticeRecord']>;

/** Passage identity is keyed by the take, so it also applies to a re-analysis of its audio. */
export function readingPair(records: PracticeRecord[]) {
  const passages = new Map<string, string>();
  for (const record of records) {
    if ((record.context?.exercise?.id ?? record.exercise_id) === 'phrase-read') {
      passages.set(record.id, record.context?.supplied.passage_id ?? STANDARD_PASSAGE_ID);
    }
  }
  return (a: Recording, b: Recording) => {
    const first = a.record_id ? passages.get(a.record_id) : undefined;
    const second = b.record_id ? passages.get(b.record_id) : undefined;
    return first === undefined || second === undefined || first === second;
  };
}
