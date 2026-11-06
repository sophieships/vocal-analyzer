import type { AnalysisReport, F1F3Resonance, MetricDisplay, SessionSummary, TimelineData } from '../application/generated';
export type Band = NonNullable<NonNullable<AnalysisReport["targets"]>[string]>;
export type Targets = NonNullable<AnalysisReport["targets"]>;
export type Ranges = NonNullable<AnalysisReport["ranges"]>;
export type Tolerances = NonNullable<AnalysisReport["band_edge_tolerances"]>;
export type NearMargins = NonNullable<AnalysisReport["near_margins"]>;
export interface EvidenceDefinition { label?: string; tier?: string; description?: string }
export interface Metric extends MetricDisplay {
  parts?: { jitter?: string; shimmer?: string };
  extras?: MetricDisplay['extras'] & {
    p5_hz?: number; p95_hz?: number; iqr_hz?: number; severity?: number; uncertainty_mae?: number;
    segment_count?: number; vowel_class_count?: number; mean_stability?: number;
    evidence_status?: EvidenceDefinition; unavailable_note?: string; reason?: string;
    confidence?: string; confidence_reasons?: string[];
  };
}
export interface StudioReport extends Omit<AnalysisReport, 'metrics' | 'targets' | 'ranges'> {
  metrics?: Metric[]; targets?: Targets; ranges?: Ranges;
}
export interface CompareSide extends Omit<SessionSummary, "timestamp"> {
  timestamp?: string; metrics?: Metric[]; timeline?: TimelineData | null; resonance?: F1F3Resonance['series'] | null; durationSeconds?: number | null; ranges?: Ranges | null;
  hasAudio?: boolean; audioUrl?: string; dateLabel?: string | null; title?: string;
}
export interface CompareModel {
  a: CompareSide; b: CompareSide; targets?: Targets; margins?: NearMargins;
  onClose?: () => void;
  /** Re-analyzes a take with today's method, from "Method changed". */
  onReanalyze?: (sessionId: string) => void;
}
