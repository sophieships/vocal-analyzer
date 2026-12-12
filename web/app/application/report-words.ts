import type { AnalysisReport } from './contracts';
import type { TranscriptSegment } from './generated';

/** The words a report carries: the transcript's segments, or the timeline's aligned words when it has none. */
export function reportWords(
  result: Pick<AnalysisReport, 'timeline' | 'transcript'>
): TranscriptSegment[] {
  const own = result.transcript?.segments;
  if (own?.length) return own;
  return result.timeline?.word_segments ?? [];
}
