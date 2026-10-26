// The Studio transport's meta line (duration, sample rate, analysis date) and
// the transcript's Whisper model line, read from a stored analysis result.
import * as recFormat from '../recordings-format';
import type {AnalysisReport, Contracts} from '../application/contracts';

function clockTime(seconds: number | null | undefined) {
  return recFormat.clock(seconds);
}

export function metricValue(result: AnalysisReport | null | undefined, key: string) {
  const metrics = (result && result.metrics) || [];
  for (const m of metrics) {
    if (m && m.key === key && m.value != null) return m.value;
  }
  return null;
}

function formatSampleRate(sr: number | null | undefined) {
  if (!sr || isNaN(sr)) return null;
  const khz = sr / 1000;
  return (Number.isInteger(khz) ? String(khz) : khz.toFixed(1)) + ' kHz';
}

function analyzedDateLabel(timestamp: string | undefined) {
  const when = recFormat.dateLabel(timestamp);
  return when ? 'analyzed ' + when : null;
}

export function buildTransportMeta(payload: Pick<Contracts["Job"], "result" | "timestamp"> & {duration_seconds?: number | null}) {
  const result = payload && payload.result;
  const parts = [];
  const durationSeconds = metricValue(result, 'duration_seconds');
  const duration = clockTime(
    durationSeconds != null ? durationSeconds : payload.duration_seconds
  );
  if (duration) parts.push(duration);
  const sampleRate = formatSampleRate(metricValue(result, 'sample_rate'));
  if (sampleRate) parts.push(sampleRate);
  const when = analyzedDateLabel(payload && payload.timestamp);
  if (when) parts.push(when);
  return parts.length ? parts.join(' · ') : 'analyzed locally';
}

export function formatTranscriptionMeta(result: AnalysisReport) {
  const status = result && result.transcript_status;
  if (!status || status.state !== 'available') return '';
  const requested = status.requested_backend || '';
  const resolved = status.backend || '';
  const model = status.model || (result.transcript && result.transcript.model_name) || '';
  const backend = requested && resolved && requested !== resolved
    ? requested + ' -> ' + resolved
    : (resolved || requested);
  const parts = [];
  if (model) parts.push(model);
  if (backend) parts.push(backend);
  return parts.length ? 'Whisper ' + parts.join(' · ') : '';
}
