import type { Metric, Band, Targets, Ranges, Tolerances, NearMargins } from './types';
import { evidence } from '../application/catalog.json';
import { bandStatus, bandStatusText } from '../band-status';
/*
 * Pure logic for the Studio renderer — extracted from studio.ts so the branch
 * matrix (verdict phrasing, the key->family fallback for pre-tagging sessions,
 * evidence-tier mapping) is unit-testable without a DOM, and so the fallback
 * family map can be drift-checked against the Python registry.
 */

  // Recording metadata (the "Other" family) isn't shown as a metric bay; only
  // the four vocal families are, in this order.
export const FAMILY_ORDER = ["Pitch", "Resonance", "Weight & quality", "Spectral & sibilants"];

  // Fallback family/default-by-key, mirroring the registry taxonomy
  // (_METRIC_FAMILIES / _FAMILY_DEFAULT_KEYS), used when a metric lacks the
  // server-supplied `family` field — i.e. sessions analyzed before the registry
  // started tagging families. A Python test drift-checks this against the
  // registry, so keep them in sync.
export const FALLBACK_FAMILY: Record<string, string> = {
    f0: "Pitch", f0_tilt_coherence: "Pitch", pitch_expressiveness: "Pitch",
    f0_distribution: "Pitch", pitch_range: "Pitch", pitch_dynamism_quotient: "Pitch",
    percentage_voiced: "Pitch",
    formant_dispersion: "Resonance", vtl_cm: "Resonance", f1_median: "Resonance",
    f2_median: "Resonance", f3_median: "Resonance", f4_median: "Resonance",
    formant_ceiling_hz: "Resonance", per_vowel_coverage: "Resonance",
    hnr_db: "Weight & quality", cpps_db: "Weight & quality",
    voice_quality: "Weight & quality",
    voice_quality_perception: "Weight & quality",
    jitter_local: "Weight & quality", shimmer_local: "Weight & quality",
    alpha_ratio: "Spectral & sibilants", hammarberg_index: "Spectral & sibilants",
    spectral_slope: "Spectral & sibilants", sibilant_cog: "Spectral & sibilants",
    sibilant_spread: "Spectral & sibilants", sibilant_skewness: "Spectral & sibilants",
    sibilant_kurtosis: "Spectral & sibilants",
  };
export const FALLBACK_DEFAULT: Record<string, string> = {
    Pitch: "f0", Resonance: "formant_dispersion",
    "Weight & quality": "hnr_db", "Spectral & sibilants": "alpha_ratio",
  };

  // Compact cell labels for sessions whose payloads predate the registry's
  // `short_label` field. Mirrors _SHORT_LABELS in metric_registry.py and is
  // drift-checked by a Python test, like FALLBACK_FAMILY.
export const FALLBACK_SHORT_LABEL: Record<string, string> = {
    f0: "Median F0", f0_tilt_coherence: "F0 / tilt coherence",
    pitch_expressiveness: "Expressiveness", f0_distribution: "Distribution",
    pitch_range: "Pitch range", pitch_dynamism_quotient: "Dynamism (PDQ)",
    percentage_voiced: "% Voiced", formant_dispersion: "Formant dispersion",
    vtl_cm: "Vocal tract length", f1_median: "F1 median", f2_median: "F2 median",
    f3_median: "F3 median", f4_median: "F4 median",
    formant_ceiling_hz: "Formant ceiling", per_vowel_coverage: "Per-vowel coverage",
    hnr_db: "HNR · clarity", cpps_db: "CPPS", voice_quality: "Voice quality H1*",
    voice_quality_perception: "PVQD perception", jitter_local: "Jitter",
    shimmer_local: "Shimmer", alpha_ratio: "Alpha ratio",
    hammarberg_index: "Hammarberg", spectral_slope: "Spectral slope",
    sibilant_cog: "Sibilant CoG", sibilant_spread: "Sibilant spread",
    sibilant_skewness: "Sibilant skewness", sibilant_kurtosis: "Sibilant kurtosis",
    speaker_similarity: "Speaker similarity", num_voiced_frames: "Voiced frames",
    duration_seconds: "Duration", sample_rate: "Sample rate",
  };

export function shortLabelOf(m: Metric) {
    return m.short_label || FALLBACK_SHORT_LABEL[m.key] || m.label || m.key;
  }

  // Evidence tier -> dot class. The labels come from the evidence catalog, so
  // the dots, the legend and the catalog name each tier the same way.
const EVIDENCE_CLASS: Record<string, string> = {
    "externally anchored": "ev-anchored",
    "continuity-tested": "ev-continuity",
    "descriptive only": "ev-descriptive",
    experimental: "ev-perception",
    "externally validated perception": "ev-perception",
  };
const EVIDENCE_TIERS: Record<string, {label: string}> = evidence.tiers;

export function byKey(metrics: Metric[] | undefined, key: string) {
    metrics = metrics || [];
    for (var i = 0; i < (metrics || []).length; i++) {
      if (metrics[i] && metrics[i].key === key) return metrics[i];
    }
    return null;
  }

// Metrics the report lists without a value because they could not be
// measured, each with the registry's plain-language reason.
export function isUnmeasured(m: Metric) {
    return m.value == null && !!(m.extras && m.extras.unavailable_note);
  }
export function unavailableNotes(metrics: Metric[]) {
    return metrics
      .filter(isUnmeasured)
      .map(function (m) { return { key: m.key, label: shortLabelOf(m), note: m.extras!.unavailable_note! }; });
  }

// Measurement warnings the registry tags with a reason code: noise, a sample
// rate below 16 kHz, clipping, and high pitch for resonance. These change how
// to read this take's numbers; every other warning stays out of Studio.
export function recordingQualityNotes(metrics: Metric[]) {
    return metrics
      .filter(function (m) { return m.category === "warning" && !!(m.extras && m.extras.reason) && !!m.formatted_value; })
      .map(function (m) { return m.formatted_value!; });
  }

// The recording-quality warnings behind a low-confidence metric: those whose reason code is one
// of the metric's confidence reasons. The Explain sheet lists them under "In this recording".
export function confidenceConditions(metric: Metric, metrics: Metric[]) {
    var reasons = (metric.extras && metric.extras.confidence_reasons) || [];
    if (!lowConfidence(metric)) return [];
    return metrics
      .filter(function (m) { return m.category === "warning" && !!m.formatted_value && reasons.indexOf(m.extras?.reason ?? "") >= 0; })
      .map(function (m) { return m.formatted_value!; });
  }

var NUMBER_WORDS = ["no", "one", "two", "three", "four", "five", "six"];
function counted(count: number, one: string, many: string, word?: boolean) {
    return (word && count < NUMBER_WORDS.length ? NUMBER_WORDS[count] : String(count)) + " " + (count === 1 ? one : many);
  }

// The "Everything measured" sentence: "18 measurements in four families, two vowel charts, and
// 3 things this recording couldn't give." Vowel charts and unmeasured things are left out at zero.
export function measuredSummary(counts: { measurements: number; families: number; vowelCharts: number; unmeasured: number }) {
    var parts = [counted(counts.measurements, "measurement", "measurements") + " in " + counted(counts.families, "family", "families", true)];
    if (counts.vowelCharts) parts.push(counted(counts.vowelCharts, "vowel chart", "vowel charts", true));
    if (counts.unmeasured) parts.push(counted(counts.unmeasured, "thing", "things") + " this recording couldn't give");
    var last = parts.pop()!;
    return (parts.length ? parts.join(", ") + (parts.length > 1 ? ", and " : " and ") : "") + last + ".";
  }

export function familyOf(m: Metric) { return m.family || FALLBACK_FAMILY[m.key] || "Other"; }
export function isLead(m: Metric) {
    return m.is_family_default || FALLBACK_DEFAULT[familyOf(m)] === m.key;
  }

export function lean(c: string | null | undefined) {
    if (c === "masculine") return "masculine-leaning";
    if (c === "feminine") return "feminine-leaning";
    if (c === "androgynous") return "androgynous";
    return null;
  }
export function cap(s: string) { return s.charAt(0).toUpperCase() + s.slice(1); }

export function verdictText(metrics: Metric[] | undefined, codingOn?: boolean | null) {
    if (codingOn === false) return "Tracking your voice — gender coding is off.";
    var pc = byKey(metrics, "f0")?.classification;
    var rc = byKey(metrics, "formant_dispersion")?.classification;
    var parts = [];
    if (lean(pc)) parts.push(lean(pc) + " pitch");
    if (lean(rc)) parts.push(lean(rc) + " resonance");
    if (!parts.length) return "Tracking your voice — gender coding is off.";
    return cap(parts.join(", ")) + ".";
  }

  // Split a metric into {value, unit} for big-value/small-unit rendering.
  // Simple Hz values round to integers (the decimals carry no perceptual
  // meaning at display size); compound values (distributions, ranges) and
  // other units reuse the registry's formatted_value with the unit peeled
  // off, so the displayed precision can't drift from the other renderers.
export function splitValueUnit(metric: Metric | null | undefined) {
    if (!metric) return null;
    var unit = metric.unit || "";
    var fv = metric.formatted_value || "";
    var simpleHz = fv === "" || /^-?[\d.,]+\s?Hz$/.test(fv);
    if (unit === "Hz" && metric.value != null && simpleHz) {
      return { value: String(Math.round(metric.value)), unit: unit };
    }
    if (unit && fv.length > unit.length && fv.slice(-unit.length) === unit) {
      return { value: fv.slice(0, -unit.length).trim(), unit: unit };
    }
    return { value: fv, unit: "" };
  }

  // ── bay-cell status captions + mini target meters ──────────────────────────

  // Legacy payloads predate served expressiveness targets; keep the profile's
  // 3-6 ST default as a display-only fallback. Current payloads always win.
export const EXPRESSIVENESS_FALLBACK = { low: 3, high: 6 };

export function targetOrLegacyFallback(targets: Targets | undefined, key: string, fallback: Band) {
    targets = targets || {};
    return Object.prototype.hasOwnProperty.call(targets, key) ? targets[key] : fallback;
  }

  // One-line cell captions for metrics without a target band — descriptive
  // context only (what the number is), never an invented threshold.
export const CELL_CAPTIONS: Record<string, string> = {
    percentage_voiced: "of frames",
    pitch_dynamism_quotient: "descriptive",
    pitch_range: "descriptive",
    f0_tilt_coherence: "descriptive correlation",
    hnr_db: "voice clarity",
    cpps_db: "voice clarity",
    alpha_ratio: "LTAS",
    hammarberg_index: "LTAS",
    spectral_slope: "LTAS",
    jitter_local: "descriptive",
    shimmer_local: "descriptive",
    sibilant_cog: "/s/ brightness",
    sibilant_spread: "descriptive",
    sibilant_skewness: "descriptive",
    sibilant_kurtosis: "descriptive",
    formant_ceiling_hz: "analysis setting",
    num_voiced_frames: "frame count",
    speaker_similarity: "tracking cue",
  };
export const FORMANT_TONES: Record<string, string> = { f1_median: "f1", f2_median: "f2", f3_median: "f3" };

// A metric the analyzer flags as low confidence reads "about" before its
// distance; the state itself does not change.
export function lowConfidence(metric: Metric | null | undefined) {
    return !!metric && !!metric.extras && metric.extras.confidence === "low";
  }

  // Status caption for one bay cell -> {caption, tone?} or null (no caption).
  // Target-band status for the leads, including the editable expressiveness
  // continuity target; descriptive context for the rest.
export function cellStatus(
    metric: Metric, targets: Targets = {}, tolerances: Tolerances = {}, margins: NearMargins = {}
  ) {
    var approx = lowConfidence(metric);
    if (metric.key === "f0") {
      var ps = leadStatus("pitch", metric, targets, tolerances, margins);
      return ps ? { caption: bandStatusText(ps, "Hz", approx) } : null;
    }
    if (metric.key === "formant_dispersion") {
      var rs = leadStatus("resonance", metric, targets, tolerances, margins);
      if (!rs) return { caption: "primary resonance metric" };
      return { caption: "primary resonance metric · " + bandStatusText(rs, "Hz", approx) };
    }
    if (metric.key === "pitch_expressiveness") {
      var expressivenessBand = targetOrLegacyFallback(
        targets || {}, "expressiveness", EXPRESSIVENESS_FALLBACK
      );
      var es = bandStatus(
        "expressiveness", metric.value, expressivenessBand,
        (margins || {}).expressiveness, (tolerances || {}).expressiveness
      );
      return es ? { caption: bandStatusText(es, "ST", approx) } : null;
    }
    if (FORMANT_TONES[metric.key]) {
      return { caption: metric.key.slice(0, 2).toUpperCase(), tone: FORMANT_TONES[metric.key] };
    }
    var caption = CELL_CAPTIONS[metric.key];
    return caption ? { caption: caption } : null;
  }

  // Compound-value cells rendered as smaller mono pieces (dim separators)
  // instead of one wrapping string -> {main: [{text, dim?}], caption} or null
  // for ordinary single-value metrics. Uses the structured extras when
  // present; without them the cell falls back to the formatted string.
export function compactCell(metric: Metric) {
    var x = metric.extras || {};
    if (metric.key === "f0_distribution" && x.p5_hz != null && x.p95_hz != null && metric.value != null) {
      var caption = "p5 · median · p95";
      if (x.iqr_hz != null) caption += " · IQR " + Math.round(x.iqr_hz) + " Hz";
      return {
        main: [
          { text: String(Math.round(x.p5_hz)) },
          { text: " / ", dim: true },
          { text: String(Math.round(metric.value)) },
          { text: " / ", dim: true },
          { text: String(Math.round(x.p95_hz)) },
        ],
        caption: caption,
      };
    }
    if (metric.key === "voice_quality_perception" && x.severity != null) {
      var main = [{ text: "severity " + Math.round(x.severity * 10) / 10 + " / 100" }];
      var pvqdCaption = "CAPE-V VAS (predicted) · not a gender score";
      if (x.uncertainty_mae != null) {
        pvqdCaption += " · typical held-out error (MAE) on PVQD: " + Math.round(x.uncertainty_mae * 10) / 10;
      }
      return { main: main, caption: pvqdCaption };
    }

    if (metric.key === "per_vowel_coverage" && x.segment_count != null && x.vowel_class_count != null) {
      var pvCaption = "segments / vowel classes";
      if (x.mean_stability != null) {
        pvCaption += " · stability " + (Math.round(x.mean_stability * 100) / 100).toFixed(2);
      }
      return {
        main: [
          { text: String(x.segment_count) },
          { text: " / ", dim: true },
          { text: String(x.vowel_class_count) },
        ],
        caption: pvCaption,
      };
    }
    if (metric.key === "jitter_shimmer" && metric.parts) {
      return {
        main: [
          { text: metric.parts.jitter },
          { text: " / ", dim: true },
          { text: metric.parts.shimmer },
        ],
        caption: "descriptive",
      };
    }
    return null;
  }

  // Fold jitter + shimmer into one display entry (prototype: a single
  // "JITTER / SHIMMER" cell). Evidence/tooltip ride on jitter's; both carry
  // the same descriptive tier.
export function mergedJitterShimmer(jitter: Metric, shimmer: Metric) {
    return {
      key: "jitter_shimmer",
      short_label: "Jitter / Shimmer",
      label: "Local jitter / local shimmer",
      category: jitter.category,
      tooltip: jitter.tooltip,
      extras: jitter.extras,
      unit: "",
      value: jitter.value,
      formatted_value: jitter.formatted_value + " / " + shimmer.formatted_value,
      parts: { jitter: jitter.formatted_value, shimmer: shimmer.formatted_value },
    };
  }

  // Mini target meter (.mm) model -> {bandLeft, bandRight, val} as 0–100
  // percentages, or null when the metric has no band to draw. The display
  // span is the full reference range (same scale as the spectrum) so the
  // dot's position means the same thing everywhere.
export function cellMeter(metric: Metric | null | undefined, targets: Targets = {}, ranges: Ranges = {}) {
    if (!metric || metric.value == null) return null;
    targets = targets || {};
    ranges = ranges || {};
    var spec = null;
    if (metric.key === "f0" && targets.pitch && ranges.pitch) {
      spec = {
        band: targets.pitch,
        span: { low: ranges.pitch.masculine.low, high: ranges.pitch.feminine.high },
      };
    } else if (metric.key === "formant_dispersion" && targets.resonance && ranges.formant_dispersion) {
      spec = {
        band: targets.resonance,
        span: {
          low: ranges.formant_dispersion.masculine.low,
          high: ranges.formant_dispersion.feminine.high,
        },
      };
    } else if (metric.key === "pitch_expressiveness") {
      var target = targetOrLegacyFallback(targets, "expressiveness", EXPRESSIVENESS_FALLBACK);
      if (!target) return null;
      spec = {
        band: target,
        span: { low: 0, high: Math.max(6, target.high, metric.value) },
      };
    }
    if (!spec) return null;
    var span = spec.span.high - spec.span.low;
    if (!(span > 0) || spec.band.low == null || spec.band.high == null) return null;
    function pct(v: number) {
      return Math.max(0, Math.min(100, ((v - spec!.span.low) / span) * 100));
    }
    return { bandLeft: pct(spec.band.low), bandRight: pct(spec.band.high), val: pct(metric.value) };
  }

  // A lead metric's status against its target band, through the shared
  // classifier (band-status.ts) with the report's tolerance and near margin.
function leadStatus(
    key: "pitch" | "resonance", metric: Metric | null | undefined,
    targets: Targets | null | undefined, tolerances: Tolerances | null | undefined,
    margins: NearMargins | null | undefined
  ) {
    if (!metric) return null;
    return bandStatus(
      key, metric.value, (targets || {})[key], (margins || {})[key], (tolerances || {})[key]
    );
  }

export function fmtHz(v: number) { return Math.round(v) + " Hz"; }
export function fmtBand(band: Band) { return Math.round(band.low) + "–" + Math.round(band.high) + " Hz"; }

export function genderCodingOn(metrics: Metric[] | undefined) {
    return !!(
      byKey(metrics, "f0")?.classification ||
      byKey(metrics, "formant_dispersion")?.classification
    );
  }

  // Evidence info ({cls, label}) for a metric's tier, or null.
export function evidenceInfo(metric: Metric) {
    var status = metric.extras && metric.extras.evidence_status;
    var tier = status && status.tier;
    if (!tier || !EVIDENCE_CLASS[tier]) return null;
    return { cls: EVIDENCE_CLASS[tier], label: EVIDENCE_TIERS[tier].label };
  }

// The legend's entries, one per dot colour; tiers that share a colour share an
// entry, their catalog labels joined.
export function evidenceLegend() {
    var entries: {cls: string; label: string}[] = [];
    Object.keys(EVIDENCE_CLASS).forEach(function (tier) {
      var cls = EVIDENCE_CLASS[tier], label = EVIDENCE_TIERS[tier].label;
      var entry = entries.find(function (e) { return e.cls === cls; });
      if (entry) entry.label += " / " + label;
      else entries.push({ cls: cls, label: label });
    });
    return entries;
  }

