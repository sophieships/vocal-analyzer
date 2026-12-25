import type { Metric } from './types';
/*
 * Pure logic for the Studio renderer — extracted from studio.ts so its branches are
 * unit-testable without a DOM.
 */

// The explain sheet's text: the metric's tooltip, and for the voice-quality rating the model's
// typical error, which its row does not carry (STUDIO.md, All measurements).
export function explanationOf(m: Metric) {
  const mae = m.extras && m.extras.uncertainty_mae;
  if (m.key !== 'voice_quality_perception' || mae == null) return m.tooltip || '';
  return m.tooltip + ' Typically off by about ' + Math.round(mae) + ' points.';
}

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

// The registry tags recording-quality warnings with the corresponding evidence reason.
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
// distance; the state itself does not change. With three or more caveats the
// analyzer grades a metric 'unavailable' but can keep its value: a value shown
// at that grade is low confidence too.
export function lowConfidence(metric: Metric | null | undefined) {
  const confidence = metric?.extras?.confidence;
  return confidence === 'low' || (confidence === 'unavailable' && metric?.value != null);
}

// What a row of All measurements shows as its value.
export function rowValue(metric: Metric): string {
  const severity = metric.extras?.severity;
  if (metric.key === 'voice_quality_perception' && severity != null)
    return 'severity ' + Math.round(severity * 10) / 10 + ' / 100';
  const parts = splitValueUnit(metric);
  if (!parts || parts.value === '') return '—';
  return parts.unit ? parts.value + ' ' + parts.unit : parts.value;
}
