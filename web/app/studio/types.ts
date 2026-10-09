import type { AnalysisReport, MetricDisplay, SessionSummary, TimelineData } from '../application/generated';
export type Band = NonNullable<NonNullable<AnalysisReport["targets"]>[string]>;
export type SpectrumRange = NonNullable<AnalysisReport["ranges"]>[string];
export type Targets = NonNullable<AnalysisReport["targets"]>;
export type Ranges = NonNullable<AnalysisReport["ranges"]>;
export type Tolerances = NonNullable<AnalysisReport["band_edge_tolerances"]>;
export interface EvidenceDefinition { label?: string; tier?: string; description?: string }
export interface EvidenceStatus extends Record<string, unknown> { metrics?: unknown[]; validation_boundary?: string; counts?: Record<string, number>; tiers?: Record<string, EvidenceDefinition> }
export interface Metric extends MetricDisplay {
  docsUrl?: string;
  parts?: { jitter?: string; shimmer?: string };
  extras?: MetricDisplay['extras'] & {
    p5_hz?: number; p95_hz?: number; iqr_hz?: number; severity?: number; uncertainty_mae?: number;
    segment_count?: number; vowel_class_count?: number; mean_stability?: number; confidence?: string;
    evidence_status?: EvidenceDefinition; method?: string; unavailable_note?: string; reason?: string;
  };
}
export interface StudioReport extends Omit<AnalysisReport, 'metrics' | 'targets' | 'ranges' | 'evidence_status'> {
  metrics?: Metric[]; targets?: Targets; ranges?: Ranges; evidence_status?: EvidenceStatus;
}
export interface CompareSide extends Omit<SessionSummary, "timestamp"> {
  timestamp?: string; metrics?: Metric[]; timeline?: TimelineData | null; durationSeconds?: number | null; ranges?: Ranges | null;
  hasAudio?: boolean; audioUrl?: string; dateLabel?: string | null; title?: string;
}
export interface CompareModel { a: CompareSide; b: CompareSide; targets?: Targets; onClose?: () => void }
