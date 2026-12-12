import { reportBlob, type AnalysisResult } from '../application/analysis-report-payload';
import { ApplicationError, validate, type Contracts } from '../application/contracts';
import type { SessionRow, StoredSession } from './types';

export type Completion = Omit<Contracts['Session'], 'result'> & { result: AnalysisResult | null };

/** A legacy producer supplies the object. The current worker already encoded it. */
export function prepareSession({ result, ...identity }: Completion) {
  const attached = result && 'blob' in result;
  const index = validate('Session', { ...identity, result: attached ? result.index : result });
  const blob = attached ? result.blob : index.result && reportBlob(index.result);
  return {
    index,
    stored: {
      session: { ...identity, result: blob },
      analyzedAt: index.result?.analysis.timestamp,
    },
  };
}

/** Blob reads must happen outside IndexedDB transactions, which close while awaiting I/O. */
export async function decodeSession({
  analyzedAt: _,
  session,
  ...row
}: SessionRow): Promise<StoredSession> {
  const blob = session?.result;
  if (!(blob instanceof Blob)) return { ...row, session: validate('Session', session) };
  const text = await blob.text();
  let result: unknown;
  try {
    result = JSON.parse(text);
  } catch {
    throw new ApplicationError('CONTRACT_INVALID', 'The saved report could not be decoded.');
  }
  // The Session validator also validates its report. A Blob must hold a report, never null.
  if (result === null) throw new ApplicationError('CONTRACT_INVALID', 'The saved report is empty.');
  return { ...row, session: validate('Session', { ...session, result }) };
}
