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

export function captureSummary(analysis: AnalysisReport['analysis'] | null) {
  if (!analysis?.audio_info) return {};
  const {
    sample_rate,
    setup_fingerprint,
    effective_bandwidth_hz,
    estimated_snr_db,
    noise_floor_dbfs,
  } = analysis.audio_info;
  return {
    audio_info: {
      sample_rate,
      setup_fingerprint,
      effective_bandwidth_hz,
      estimated_snr_db,
      noise_floor_dbfs,
    },
    pitch_confidence: analysis.metric_evidence?.pitch?.confidence,
    pitch_iqr_hz: analysis.pitch?.iqr_hz ?? undefined,
    sibilant_cog_hz: analysis.sibilants?.center_of_gravity_hz,
    sibilant_duration_s: analysis.sibilants?.total_duration_s,
    resonance_scale_voiced_s: analysis.resonance_scale?.voiced_s,
  };
}
