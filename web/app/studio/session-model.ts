import type { CompareSide } from './types';
import * as recFormat from '../recordings-format';
import { metricValue } from './metric-value';
import { captureSummary, sessionHeadlines } from '../application/headlines';
import type { Contracts } from '../application/contracts';
import type { AudioArtifact } from '../application/operations';

type AnalyzedSession = Contracts['Session'] & { result: Contracts['AnalysisReport'] };

/** True for a saved session that has its analysis; an entry saved without one has a null result. */
export function analyzed(session: Contracts['Session']): session is AnalyzedSession {
  return session.result !== null;
}

export function sessionModel(
  id: string,
  payload: AnalyzedSession,
  artifact: AudioArtifact | null
): CompareSide {
  const result = payload.result;
  const versions = result.analysis.analysis_method_version;
  return {
    id,
    title: recFormat.displayName(payload) || 'Recording',
    dateLabel: recFormat.dateLabel(payload && payload.timestamp),
    method_versions: {
      ...result.method_versions,
      pitch_range:
        typeof versions === 'string'
          ? versions
          : (versions?.['pitch.range'] ?? versions?.range ?? '1'),
    },
    analysisSettings: result.provenance?.analysis_settings ?? result.analysis_settings,
    durationSeconds: metricValue(result, 'duration_seconds'),
    headlines: sessionHeadlines(result),
    ...captureSummary(result.analysis),
    metrics: result.metrics || [],
    timeline: result.timeline || null,
    resonance: result.resonance_f1_f3?.series ?? null,
    ranges: result.ranges || null,
    hasAudio: payload && payload.has_audio !== false,
    audioUrl: artifact?.url,
  };
}
