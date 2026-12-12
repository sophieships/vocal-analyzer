import { reportBlob, reportIndex } from '../application/analysis-report-payload';
import { validate } from '../application/contracts';
import type { WorkerEvent } from '../application/worker-protocol';

type ResultEvent = Extract<WorkerEvent, { type: 'result' }>;

/** Validate where the graph already exists. Only the index crosses as a JS object. */
export function reportTransport(
  jobId: string,
  value: unknown
): Pick<ResultEvent, 'result' | 'artifacts' | 'reportBlob'> {
  const report = validate('AnalysisReport', value);
  const blob = reportBlob(report);
  return {
    result: reportIndex(report),
    artifacts: [{ kind: 'report', id: jobId, byteLength: blob.size, mediaType: blob.type }],
    reportBlob: blob,
  };
}
