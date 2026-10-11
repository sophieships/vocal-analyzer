import type { Metric, Band, Targets, Ranges, Tolerances } from './types';
import { evidence } from '../application/catalog.json';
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
    residual_h1_db: "Weight & quality", voice_quality_perception: "Weight & quality",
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

  // Headline as renderable parts: the phrase for a lead that sits OFF its
  // target band is emphasized (amber in the renderer) — the eye lands on the
  // lever first. Without targets nothing is emphasized; without
  // classifications it falls back to the gender-off line, like verdictText.
export function verdictParts(
    metrics: Metric[] | undefined, targets: Targets = {}, tolerances: Tolerances = {}
  ) {
    targets = targets || {};
    tolerances = tolerances || {};
    var pitch = byKey(metrics, "f0");
    var disp = byKey(metrics, "formant_dispersion");
    var ps = pitch ? bandState(pitch.value, targets.pitch, tolerances.pitch) : null;
    var rs = disp ? bandState(disp.value, targets.resonance, tolerances.resonance) : null;
    var phrases = [];
    var pc = lean(pitch?.classification);
    var rc = lean(disp?.classification);
    if (pc) phrases.push({ text: pc + " pitch", emphasis: offBand(ps) });
    if (rc) phrases.push({ text: rc + " resonance", emphasis: offBand(rs) });
    if (!phrases.length) {
      return [{ text: "Tracking your voice — gender coding is off.", emphasis: false }];
    }
    var parts = [];
    phrases.forEach(function (phrase, i) {
      if (i > 0) parts.push({ text: ", ", emphasis: false });
      parts.push({
        text: i === 0 ? cap(phrase.text) : phrase.text,
        emphasis: phrase.emphasis,
      });
    });
    parts.push({ text: ".", emphasis: false });
    return parts;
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

export function describeDelta(st: {state: string; delta: number}) {
    if (st.state === "in") return "in your target band";
    if (st.state === "edge") return "at the edge of your target band";
    // A sub-half-Hz miss must not read "0 Hz below target" — say "just".
    var rounded = Math.round(st.delta);
    if (rounded === 0) return "just " + st.state + " target";
    return rounded + " Hz " + st.state + " target";
  }

  // Status caption for one bay cell -> {caption, tone?} or null (no caption).
  // Target-band deltas for the leads, including the editable expressiveness
  // continuity target; descriptive context for the rest.
export function cellStatus(metric: Metric, targets: Targets = {}, tolerances: Tolerances = {}) {
    targets = targets || {};
    tolerances = tolerances || {};
    if (metric.key === "f0") {
      var ps = bandState(metric.value, targets.pitch, tolerances.pitch);
      return ps ? { caption: describeDelta(ps) } : null;
    }
    if (metric.key === "formant_dispersion") {
      var rs = bandState(metric.value, targets.resonance, tolerances.resonance);
      if (!rs) return { caption: "primary resonance metric" };
      return { caption: "primary resonance metric · " + describeDelta(rs) };
    }
    if (metric.key === "pitch_expressiveness") {
      var expressivenessBand = targetOrLegacyFallback(
        targets, "expressiveness", EXPRESSIVENESS_FALLBACK
      );
      var es = bandState(metric.value, expressivenessBand, tolerances.expressiveness);
      if (!es) return null;
      if (es.state === "in") return { caption: "within your expressiveness target" };
      if (es.state === "edge") return { caption: "at the edge of your expressiveness target" };
      return { caption: es.state + " your expressiveness target" };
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

  // Where a value sits relative to a {low, high} target band.
  // -> {state: 'below'|'edge'|'in'|'above', delta: distance-to-the-nearest-edge}
  // or null. 'edge' is a value within the report's band-edge tolerance of
  // either edge, on either side: re-encoding the same recording can move it
  // across the edge (docs/design/band-edge-tolerance.md).
export function bandState(
    value: number | null | undefined, band: Band | null | undefined, tolerance?: number | null
  ) {
    if (value == null || !band || band.low == null || band.high == null) return null;
    var nearest = Math.min(Math.abs(value - band.low), Math.abs(value - band.high));
    // The epsilon keeps an exact tolerance inclusive under float error (6.2 - 6 > 0.2).
    if (tolerance != null && tolerance > 0 && nearest <= tolerance + 1e-9) {
      return { state: "edge", delta: nearest };
    }
    if (value < band.low) return { state: "below", delta: band.low - value };
    if (value > band.high) return { state: "above", delta: value - band.high };
    return { state: "in", delta: 0 };
  }

function offBand(st: { state: string } | null) {
    return !!st && (st.state === "below" || st.state === "above");
  }

export function fmtHz(v: number) { return Math.round(v) + " Hz"; }
export function fmtBand(band: Band) { return Math.round(band.low) + "–" + Math.round(band.high) + " Hz"; }

  // Data-driven verdict subline (prototype: "Median 126 Hz — 19 Hz below your
  // 145–175 Hz target band ✎. Resonance is tracking well; pitch height is the
  // lever with the most headroom."). Returns an array of parts —
  // {text}, {mono} (inline number), {edit: true} (✎ link to Settings) — or
  // null when no target band applies (tracking-only profile, missing leads),
  // in which case the caller keeps its generic practice-loop sentence.
export function verdictDetail(
    metrics: Metric[] | undefined, targets: Targets = {}, tolerances: Tolerances = {}
  ) {
    targets = targets || {};
    tolerances = tolerances || {};
    var pitch = byKey(metrics, "f0");
    var disp = byKey(metrics, "formant_dispersion");
    var ps = pitch ? bandState(pitch.value, targets.pitch, tolerances.pitch) : null;
    var rs = disp ? bandState(disp.value, targets.resonance, tolerances.resonance) : null;
    if (!ps && !rs) return null;

    // Lead sentence: an off-band lead wins (pitch over resonance — the
    // stronger perceptual cue); otherwise pitch leads when it has a band.
    var leadPitch = offBand(ps) || (!offBand(rs) && !!ps);
    var lead = leadPitch
      ? { name: "Median", value: pitch!.value!, st: ps!, band: targets.pitch! }
      : { name: "Formant dispersion", value: disp!.value!, st: rs!, band: targets.resonance! };

    var parts: Array<{text?: string; mono?: string; edit?: boolean}> = [{ text: lead.name + " " }, { mono: fmtHz(lead.value) }];
    if (lead.st.state === "in") {
      parts.push({ text: " sits inside your " + fmtBand(lead.band) + " target band " });
    } else if (lead.st.state === "edge") {
      parts.push({ text: " is at the edge of your " + fmtBand(lead.band) + " target band " });
    } else if (Math.round(lead.st.delta) === 0) {
      // Sub-half-Hz miss: "— 0 Hz below your band" would contradict itself.
      parts.push({ text: " — just " + lead.st.state + " your " + fmtBand(lead.band) + " target band " });
    } else {
      parts.push({ text: " — " });
      parts.push({ mono: fmtHz(lead.st.delta) });
      parts.push({ text: " " + lead.st.state + " your " + fmtBand(lead.band) + " target band " });
    }
    parts.push({ edit: true });
    parts.push({ text: "." });

    var pIn = ps && ps.state === "in";
    var pEdge = ps && ps.state === "edge";
    var pOff = offBand(ps);
    var rIn = rs && rs.state === "in";
    var rEdge = rs && rs.state === "edge";
    var rOff = offBand(rs);
    var closing = "";
    if (pOff && rIn) closing = "Resonance is tracking well; pitch height is the lever with the most headroom.";
    else if (pOff && rOff) closing = "Resonance is off band too — pitch is usually the stronger lever.";
    else if (pOff) closing = "Pitch height is the lever with the most headroom.";
    else if (rOff && pIn) closing = "Pitch is tracking well; resonance is the lever with the most headroom.";
    else if (rOff) closing = "Resonance is the lever with the most headroom.";
    else if (pIn && rIn) closing = "Resonance is tracking well too — both leads are in their target bands.";
    else if (pEdge && rEdge) closing = "Both leads are too close to their band edges to say which side they are on.";
    else if (pEdge && rIn) closing = "Resonance is tracking well; pitch is too close to its band edge to say which side it is on.";
    else if (pEdge) closing = "Pitch is too close to its band edge to say which side it is on.";
    else if (rEdge && pIn) closing = "Pitch is tracking well; resonance is too close to its band edge to say which side it is on.";
    else if (rEdge) closing = "Resonance is too close to its band edge to say which side it is on.";
    if (closing) parts.push({ text: " " + closing });
    return parts;
  }

export function genderCodingOn(metrics: Metric[] | undefined) {
    return !!(
      byKey(metrics, "f0")?.classification ||
      byKey(metrics, "formant_dispersion")?.classification
    );
  }

  // Remove classification annotations (pure — inputs untouched) so every
  // downstream renderer behaves exactly as it does for a coding-off payload:
  // their "no classification = coding off" semantics predate the per-surface
  // toggle and stay valid unchanged.
export function stripClassifications(metrics: Metric[] | undefined) {
    return (metrics || []).map(function (m) {
      if (!m || m.classification == null) return m;
      const { classification, ...copy } = m;
      return copy;
    });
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

