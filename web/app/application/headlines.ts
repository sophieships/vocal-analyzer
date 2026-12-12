import { session_headline_keys } from './catalog.json';
import type { AnalysisReport } from './contracts';
import type { SessionSummary } from './generated';

export type SessionHeadlines = NonNullable<SessionSummary['headlines']>;

/** A report's session-list headlines: the SESSION_HEADLINE_KEYS metric values, without null ones, as the Python session listing serves them. */
export function sessionHeadlines(report: AnalysisReport): SessionHeadlines {
  const headlines: SessionHeadlines = {};
  const fallbackScale = report.analysis?.resonance_scale?.scale;
  for (const key of session_headline_keys) {
    let value = report.metrics?.find((metric) => metric.key === key)?.value;
    if (value == null && key === 'resonance_scale' && typeof fallbackScale === 'number')
      value = fallbackScale;
    if (value != null) headlines[key] = value;
  }
  return headlines;
}
