import type {
  AnalysisReport,
  F1F3Resonance,
  MetricDisplay,
  SessionSummary,
  TimelineData,
} from '../application/generated';
export type Band = NonNullable<NonNullable<AnalysisReport['targets']>[string]>;
type Targets = NonNullable<AnalysisReport['targets']>;
type Ranges = NonNullable<AnalysisReport['ranges']>;
type NearMargins = NonNullable<AnalysisReport['near_margins']>;
interface EvidenceDefinition {
  label?: string;
  tier?: string;
  description?: string;
}
export interface Metric extends MetricDisplay {
  parts?: { jitter?: string; shimmer?: string };
  extras?: MetricDisplay['extras'] & {
    p5_hz?: number;
    p95_hz?: number;
    iqr_hz?: number;
    severity?: number;
    uncertainty_mae?: number;
    segment_count?: number;
    vowel_class_count?: number;
    mean_stability?: number;
    interval_low?: number;
    interval_high?: number;
    voiced_s?: number;
    fit_rms_db?: number;
    template_variety?: number;
    evidence_status?: EvidenceDefinition;
    unavailable_note?: string;
    reason?: string;
    confidence?: string;
    confidence_reasons?: string[];
  };
}
export interface StudioReport extends Omit<AnalysisReport, 'metrics' | 'targets' | 'ranges'> {
  metrics?: Metric[];
  targets?: Targets;
  ranges?: Ranges;
}
export interface CompareSide extends Omit<SessionSummary, 'timestamp'> {
  timestamp?: string;
  analysisSettings?: AnalysisReport['analysis_settings'];
  metrics?: Metric[];
  timeline?: TimelineData | null;
  resonance?: F1F3Resonance['series'] | null;
  durationSeconds?: number | null;
  ranges?: Ranges | null;
  hasAudio?: boolean;
  audioUrl?: string;
  dateLabel?: string | null;
  title?: string;
}
export interface CompareModel {
  a: CompareSide;
  b: CompareSide;
  reference?: string | null;
  targets?: Targets;
  margins?: NearMargins;
  onClose?: () => void;
  /** Re-analyzes a take with today's method, from "Method changed". */
  onReanalyze?: (sessionId: string) => void;
}
