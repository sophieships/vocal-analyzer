import { session_headline_keys } from './catalog.json';
import type { AnalysisReport } from './contracts';

/** The index is only for committing and listing a recording. The Blob owns the full report. */
interface ReportPayload {
  blob: Blob;
  index: AnalysisReport;
}
export type AnalysisResult = AnalysisReport | ReportPayload;

export function isBlob(value: unknown): value is Blob {
  return (
    value instanceof Blob ||
    (typeof value === 'object' &&
      value !== null &&
      typeof (value as Blob).size === 'number' &&
      typeof (value as Blob).type === 'string' &&
      typeof (value as Blob).text === 'function' &&
      typeof (value as Blob).arrayBuffer === 'function')
  );
}

export function reportBlob(report: AnalysisReport): Blob {
  return new Blob([JSON.stringify(report)], { type: 'application/json' });
}

/** Keep the required wire fields and the aggregates used by captureSummary and Practice.
 * Per-vowel segments and tracks can grow with the length of the recording. */
export function summaryAnalysis({
  audio_info,
  pitch,
  metric_evidence,
  harmonicity,
  sibilants,
  resonance_scale,
  timestamp,
}: AnalysisReport['analysis']): AnalysisReport['analysis'] {
  return {
    audio_info,
    pitch,
    metric_evidence: metric_evidence?.pitch ? { pitch: metric_evidence.pitch } : undefined,
    harmonicity,
    formants: {},
    sibilants,
    resonance_scale,
    timestamp,
  };
}

/** A rerun without a new CTC alignment keeps the source's verified passage medians. */
export function carryReading(report: AnalysisReport, previous?: AnalysisReport['reading_vowels']) {
  if (
    report.alignment?.backend_name !== 'ctc_wav2vec2' &&
    previous?.method_versions?.ctc_wav2vec2 &&
    Object.keys(previous.vowels).length
  )
    return { ...report, reading_vowels: previous };
  return report;
}

export function reportIndex(report: AnalysisReport): AnalysisReport {
  const { provenance, method_versions, runtime_sha256 } = report;
  return {
    analysis: {
      ...summaryAnalysis(report.analysis),
      measurement_warnings: report.analysis.measurement_warnings,
    },
    metrics: report.metrics
      ?.filter(({ key }) => session_headline_keys.includes(key))
      .map(({ key, category, label, value }) => ({ key, category, label, value })),
    reading_vowels: report.reading_vowels,
    method_versions,
    runtime_sha256,
    provenance,
  };
}
