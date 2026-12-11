import type { Metric } from './types';
import { evidence } from '../application/catalog.json';
/*
 * Pure logic for the Studio renderer — extracted from studio.ts so the branch
 * matrix (verdict phrasing, the key->family fallback for pre-tagging sessions,
 * evidence-tier mapping) is unit-testable without a DOM, and so the fallback
 * family map can be drift-checked against the Python registry.
 */

// Recording metadata (the "Other" family) isn't shown as a metric bay; only
// the four vocal families are, in this order.
export const FAMILY_ORDER = ['Pitch', 'Resonance', 'Weight & quality', 'Spectral & sibilants'];

// Fallback family/default-by-key, mirroring the registry taxonomy
// (_METRIC_FAMILIES / _FAMILY_DEFAULT_KEYS), used when a metric lacks the
// server-supplied `family` field — i.e. sessions analyzed before the registry
// started tagging families. A Python test drift-checks this against the
// registry, so keep them in sync.
export const FALLBACK_FAMILY: Record<string, string> = {
  f0: 'Pitch',
  f0_tilt_coherence: 'Pitch',
  pitch_expressiveness: 'Pitch',
  f0_distribution: 'Pitch',
  pitch_range: 'Pitch',
  pitch_dynamism_quotient: 'Pitch',
  percentage_voiced: 'Pitch',
  formant_dispersion: 'Resonance',
  resonance_scale: 'Resonance',
  vtl_cm: 'Resonance',
  f1_median: 'Resonance',
  f2_median: 'Resonance',
  f3_median: 'Resonance',
  f4_median: 'Resonance',
  formant_ceiling_hz: 'Resonance',
  per_vowel_coverage: 'Resonance',
  hnr_db: 'Weight & quality',
  cpps_db: 'Weight & quality',
  voice_quality: 'Weight & quality',
  voice_quality_perception: 'Weight & quality',
  jitter_local: 'Weight & quality',
  shimmer_local: 'Weight & quality',
  alpha_ratio: 'Spectral & sibilants',
  hammarberg_index: 'Spectral & sibilants',
  spectral_slope: 'Spectral & sibilants',
  sibilant_cog: 'Spectral & sibilants',
  sibilant_spread: 'Spectral & sibilants',
  sibilant_skewness: 'Spectral & sibilants',
  sibilant_kurtosis: 'Spectral & sibilants',
};
const FALLBACK_DEFAULT: Record<string, string> = {
  Pitch: 'f0',
  Resonance: 'formant_dispersion',
  'Weight & quality': 'hnr_db',
  'Spectral & sibilants': 'alpha_ratio',
};

// Compact cell labels for sessions whose payloads predate the registry's
// `short_label` field. Mirrors SHORT_LABELS in short_labels.py and is
// drift-checked by a Python test, like FALLBACK_FAMILY.
export const FALLBACK_SHORT_LABEL: Record<string, string> = {
  f0: 'Median F0',
  f0_tilt_coherence: 'F0 / tilt coherence',
  pitch_expressiveness: 'Expressiveness',
  f0_distribution: 'Distribution',
  pitch_range: 'Pitch range',
  pitch_dynamism_quotient: 'Relative pitch variation',
  percentage_voiced: '% Voiced',
  formant_dispersion: 'Formant dispersion',
  resonance_scale: 'Resonance scale',
  vtl_cm: 'Apparent tract length',
  f1_median: 'F1 median',
  f2_median: 'F2 median',
  f3_median: 'F3 median',
  f4_median: 'F4 median',
  formant_ceiling_hz: 'Formant search limit',
  per_vowel_coverage: 'Per-vowel coverage',
  hnr_db: 'HNR, clarity',
  cpps_db: 'CPPS',
  voice_quality: 'Voice quality H1*',
  voice_quality_perception: 'Voice quality, estimated',
  jitter_local: 'Jitter',
  shimmer_local: 'Shimmer',
  alpha_ratio: 'Alpha ratio',
  hammarberg_index: 'Hammarberg',
  spectral_slope: 'Spectral slope',
  sibilant_cog: 'Sibilant CoG',
  sibilant_spread: 'Sibilant spread',
  sibilant_skewness: 'Sibilant skewness',
  sibilant_kurtosis: 'Sibilant kurtosis',
  speaker_similarity: 'Speaker similarity',
  num_voiced_frames: 'Voiced frames',
  duration_seconds: 'Duration',
  sample_rate: 'Sample rate',
};

export function shortLabelOf(m: Metric) {
  if (m.key === 'vtl_cm') return FALLBACK_SHORT_LABEL.vtl_cm;
  return m.short_label || FALLBACK_SHORT_LABEL[m.key] || m.label || m.key;
}

// The explain sheet's text: the metric's tooltip, and for the voice-quality rating the model's
// typical error, which its row does not carry (STUDIO.md, All measurements).
export function explanationOf(m: Metric) {
  const mae = m.extras && m.extras.uncertainty_mae;
  if (m.key !== 'voice_quality_perception' || mae == null) return m.tooltip || '';
  return m.tooltip + ' Typically off by about ' + Math.round(mae) + ' points.';
}

const EVIDENCE_TIERS: Record<string, { label: string }> = evidence.tiers;

export function byKey(metrics: Metric[] | undefined, key: string) {
  metrics = metrics || [];
  for (let i = 0; i < (metrics || []).length; i++) {
    if (metrics[i] && metrics[i].key === key) return metrics[i];
  }
  return null;
}

// Metrics the report lists without a value because they could not be
// measured, each with the registry's plain-language reason.
export function isUnmeasured(m: Metric) {
  return m.value == null && !!(m.extras && m.extras.unavailable_note);
}

// Measurement warnings the registry tags with a reason code: noise, a sample
// rate below 16 kHz, clipping, and high pitch for resonance. These change how
// to read this take's numbers; every other warning stays out of Studio.
export function recordingQualityNotes(metrics: Metric[]) {
  return metrics
    .filter(function (m) {
      return m.category === 'warning' && !!(m.extras && m.extras.reason) && !!m.formatted_value;
    })
    .map(function (m) {
      return m.formatted_value!;
    });
}

// The recording-quality warnings behind a low-confidence metric: those whose reason code is one
// of the metric's confidence reasons. The Explain sheet lists them under "In this recording".
export function confidenceConditions(metric: Metric, metrics: Metric[]) {
  const reasons = (metric.extras && metric.extras.confidence_reasons) || [];
  if (!lowConfidence(metric)) return [];
  return metrics
    .filter(function (m) {
      return (
        m.category === 'warning' &&
        !!m.formatted_value &&
        reasons.indexOf(m.extras?.reason ?? '') >= 0
      );
    })
    .map(function (m) {
      return m.formatted_value!;
    });
}

export function familyOf(m: Metric) {
  return m.family || FALLBACK_FAMILY[m.key] || 'Other';
}
export function isLead(m: Metric) {
  return m.is_family_default || FALLBACK_DEFAULT[familyOf(m)] === m.key;
}

// Split a metric into {value, unit} for big-value/small-unit rendering.
// Simple Hz values round to integers (the decimals carry no perceptual
// meaning at display size); compound values (distributions, ranges) and
// other units reuse the registry's formatted_value with the unit peeled
// off, so the displayed precision can't drift from the other renderers.
export function splitValueUnit(metric: Metric | null | undefined) {
  if (!metric) return null;
  const unit = metric.unit || '';
  const fv = metric.formatted_value || '';
  const simpleHz = fv === '' || /^-?[\d.,]+\s?Hz$/.test(fv);
  if (unit === 'Hz' && metric.value != null && simpleHz) {
    return { value: String(Math.round(metric.value)), unit: unit };
  }
  if (unit && fv.length > unit.length && fv.slice(-unit.length) === unit) {
    return { value: fv.slice(0, -unit.length).trim(), unit: unit };
  }
  return { value: fv, unit: '' };
}

// A metric the analyzer flags as low confidence reads "about" before its
// distance; the state itself does not change.
export function lowConfidence(metric: Metric | null | undefined) {
  return !!metric && !!metric.extras && metric.extras.confidence === 'low';
}

// A compound value as one string that never breaks ("137 / 170 / 213 Hz"), with the line that
// names its parts, or null for an ordinary single-value metric. Uses the structured extras when
// present; without them the row shows the formatted string.
export function compactCell(metric: Metric): { value: string; detail: string | null } | null {
  const x = metric.extras || {};
  if (
    metric.key === 'f0_distribution' &&
    x.p5_hz != null &&
    x.p95_hz != null &&
    metric.value != null
  ) {
    return {
      value: [x.p5_hz, metric.value, x.p95_hz].map(Math.round).join(' / ') + ' Hz',
      detail:
        'p5, median and p95' + (x.iqr_hz != null ? '; IQR ' + Math.round(x.iqr_hz) + ' Hz' : ''),
    };
  }
  if (metric.key === 'voice_quality_perception' && x.severity != null) {
    // No caption (STUDIO.md revision 2): what the rating is and is not lives in its explain sheet.
    return { value: 'severity ' + Math.round(x.severity * 10) / 10 + ' / 100', detail: null };
  }
  if (
    metric.key === 'per_vowel_coverage' &&
    x.segment_count != null &&
    x.vowel_class_count != null
  ) {
    let detail = 'Segments and vowel classes';
    if (x.mean_stability != null)
      detail += '; stability ' + (Math.round(x.mean_stability * 100) / 100).toFixed(2);
    return { value: x.segment_count + ' / ' + x.vowel_class_count, detail: detail };
  }
  if (
    metric.key === 'resonance_scale' &&
    metric.value != null &&
    x.interval_low != null &&
    x.interval_high != null
  ) {
    const parts = [
      '95% interval ' + x.interval_low.toFixed(2) + '×–' + x.interval_high.toFixed(2) + '×',
    ];
    if (x.voiced_s != null) parts.push(x.voiced_s.toFixed(1) + ' s voiced');
    return {
      value: metric.formatted_value || metric.value.toFixed(2) + '×',
      detail: parts.join('; '),
    };
  }
  if (metric.key === 'jitter_shimmer' && metric.parts) {
    return { value: metric.parts.jitter + ' / ' + metric.parts.shimmer, detail: null };
  }
  return null;
}

// Fold jitter + shimmer into one row. Evidence and tooltip ride on jitter's; both carry the
// same descriptive tier.
export function mergedJitterShimmer(jitter: Metric, shimmer: Metric): Metric {
  return {
    key: 'jitter_shimmer',
    short_label: 'Jitter / Shimmer',
    label: 'Local jitter / local shimmer',
    category: jitter.category,
    tooltip: jitter.tooltip,
    extras: jitter.extras,
    unit: '',
    value: jitter.value,
    formatted_value: jitter.formatted_value + ' / ' + shimmer.formatted_value,
    parts: { jitter: jitter.formatted_value, shimmer: shimmer.formatted_value },
  };
}

// The catalog's name for a metric's evidence tier ("Externally anchored"), or null.
export function evidenceLabel(metric: Metric) {
  const tier = metric.extras && metric.extras.evidence_status && metric.extras.evidence_status.tier;
  return tier && Object.hasOwn(EVIDENCE_TIERS, tier) ? EVIDENCE_TIERS[tier].label : null;
}
