import type {CompareSide} from './types';
import * as recFormat from '../recordings-format';
import {metricValue} from './transport-meta';
import {sessionHeadlines} from '../application/headlines';
import type {Contracts} from '../application/contracts';
import type {AudioArtifact} from '../application/operations';

export function sessionModel(id: string, payload: Contracts["Session"], artifact: AudioArtifact | null): CompareSide {
  const result = payload.result;
  return {
    id,
    title: (payload && (payload.filename || payload.label)) || 'Recording',
    dateLabel: recFormat.dateLabel(payload && payload.timestamp),
    method_versions: result.method_versions,
    durationSeconds: metricValue(result, 'duration_seconds'),
    headlines: sessionHeadlines(result),
    metrics: result.metrics || [],
    timeline: result.timeline || null,
    ranges: result.ranges || null,
    hasAudio: payload && payload.has_audio !== false,
    audioUrl: artifact?.url,
  };
}
