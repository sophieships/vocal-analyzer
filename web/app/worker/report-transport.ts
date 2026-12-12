import { carryReading, reportBlob, reportIndex } from '../application/analysis-report-payload';
import { type AnalysisReport, validate } from '../application/contracts';
import type { WorkerEvent } from '../application/worker-protocol';

type ResultEvent = Extract<WorkerEvent, { type: 'result' }>;

/** Validate where the graph already exists. Only the index crosses as a JS object. */
export function reportTransport(
  jobId: string,
  value: unknown,
  previous?: AnalysisReport['reading_vowels']
): Pick<ResultEvent, 'result' | 'artifacts' | 'reportBlob'> {
  const report = carryReading(validate('AnalysisReport', value), previous);
  const blob = reportBlob(report);
  return {
    result: reportIndex(report),
    artifacts: [{ kind: 'report', id: jobId, byteLength: blob.size, mediaType: blob.type }],
    reportBlob: blob,
  };
}
