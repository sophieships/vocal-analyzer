import { session_headline_keys } from './catalog.json';
import type { AnalysisReport } from './contracts';

/** The index is only for committing and listing a recording. The Blob owns the full report. */
interface ReportPayload {
  blob: Blob;
  index: AnalysisReport;
}
export type AnalysisResult = AnalysisReport | ReportPayload;

export function reportBlob(report: AnalysisReport): Blob {
  return new Blob([JSON.stringify(report)], { type: 'application/json' });
}

/** Keep the required wire fields and the aggregates used by captureSummary and Practice.
 * Per-vowel segments, evidence and tracks can grow with the length of the recording. */
export function summaryAnalysis({
  audio_info,
  pitch,
  harmonicity,
  sibilants,
  resonance_scale,
  timestamp,
}: AnalysisReport['analysis']): AnalysisReport['analysis'] {
  return { audio_info, pitch, harmonicity, formants: {}, sibilants, resonance_scale, timestamp };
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
    method_versions,
    runtime_sha256,
    provenance,
  };
}
