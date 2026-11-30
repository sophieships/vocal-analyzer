import type { AnalysisReport } from '../application/contracts';

// A metric's value in a stored analysis result, or null when the result does not carry it.
export function metricValue(result: AnalysisReport | null | undefined, key: string) {
  const metrics = (result && result.metrics) || [];
  for (const m of metrics) {
    if (m && m.key === key && m.value != null) return m.value;
  }
  return null;
}
