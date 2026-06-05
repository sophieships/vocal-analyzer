/*
 * Pure logic for the Studio renderer — extracted from studio.js so the branch
 * matrix (verdict phrasing, the key->family fallback for pre-tagging sessions,
 * evidence-tier mapping) is unit-testable without a DOM, and so the fallback
 * family map can be drift-checked against the Python registry. Attaches to
 * window in the browser / globalThis under Node (like descriptors.js).
 */
(function (root) {
  "use strict";

  // Recording metadata (the "Other" family) isn't shown as a metric bay; only
  // the four vocal families are, in this order.
  var FAMILY_ORDER = ["Pitch", "Resonance", "Weight & quality", "Spectral & sibilants"];

  // Fallback family/default-by-key, mirroring the registry taxonomy
  // (_METRIC_FAMILIES / _FAMILY_DEFAULT_KEYS), used when a metric lacks the
  // server-supplied `family` field — i.e. sessions analyzed before the registry
  // started tagging families. A Python test drift-checks this against the
  // registry, so keep them in sync.
  var FALLBACK_FAMILY = {
    f0: "Pitch", f0_tilt_coherence: "Pitch", pitch_expressiveness: "Pitch",
    f0_distribution: "Pitch", pitch_range: "Pitch", pitch_dynamism_quotient: "Pitch",
    percentage_voiced: "Pitch",
    formant_dispersion: "Resonance", vtl_cm: "Resonance", f1_median: "Resonance",
    f2_median: "Resonance", f3_median: "Resonance", f4_median: "Resonance",
    formant_ceiling_hz: "Resonance", per_vowel_coverage: "Resonance",
    hnr_db: "Weight & quality", cpps_db: "Weight & quality",
    voice_quality: "Weight & quality", voice_quality_perception: "Weight & quality",
    jitter_local: "Weight & quality", shimmer_local: "Weight & quality",
    alpha_ratio: "Spectral & sibilants", hammarberg_index: "Spectral & sibilants",
    spectral_slope: "Spectral & sibilants", sibilant_cog: "Spectral & sibilants",
    sibilant_spread: "Spectral & sibilants", sibilant_skewness: "Spectral & sibilants",
    sibilant_kurtosis: "Spectral & sibilants",
  };
  var FALLBACK_DEFAULT = {
    Pitch: "f0", Resonance: "formant_dispersion",
    "Weight & quality": "hnr_db", "Spectral & sibilants": "alpha_ratio",
  };

  // Evidence tier -> dot class + legend label.
  var EVIDENCE = {
    "externally anchored": { cls: "ev-anchored", label: "Externally anchored" },
    "continuity-tested": { cls: "ev-continuity", label: "Continuity-tested" },
    "descriptive only": { cls: "ev-descriptive", label: "Descriptive" },
    experimental: { cls: "ev-perception", label: "Experimental" },
    "externally validated perception": { cls: "ev-perception", label: "Validated perception" },
  };

  function byKey(metrics, key) {
    for (var i = 0; i < (metrics || []).length; i++) {
      if (metrics[i] && metrics[i].key === key) return metrics[i];
    }
    return null;
  }

  function familyOf(m) { return m.family || FALLBACK_FAMILY[m.key] || "Other"; }
  function isLead(m) {
    return m.is_family_default || FALLBACK_DEFAULT[familyOf(m)] === m.key;
  }

  function lean(c) {
    if (c === "masculine") return "masculine-leaning";
    if (c === "feminine") return "feminine-leaning";
    if (c === "androgynous") return "androgynous";
    return null;
  }
  function cap(s) { return s.charAt(0).toUpperCase() + s.slice(1); }

  function verdictText(metrics) {
    var pc = (byKey(metrics, "f0") || {}).classification;
    var rc = (byKey(metrics, "formant_dispersion") || {}).classification;
    var parts = [];
    if (lean(pc)) parts.push(lean(pc) + " pitch");
    if (lean(rc)) parts.push(lean(rc) + " resonance");
    if (!parts.length) return "Tracking your voice — gender coding is off.";
    return cap(parts.join(", ")) + ".";
  }

  function genderCodingOn(metrics) {
    return !!(
      (byKey(metrics, "f0") || {}).classification ||
      (byKey(metrics, "formant_dispersion") || {}).classification
    );
  }

  // Evidence info ({cls, label}) for a metric's tier, or null.
  function evidenceInfo(metric) {
    var status = metric.extras && metric.extras.evidence_status;
    var tier = status && status.tier;
    return (tier && EVIDENCE[tier]) || null;
  }

  root.vaStudioLogic = {
    FAMILY_ORDER: FAMILY_ORDER,
    FALLBACK_FAMILY: FALLBACK_FAMILY,
    FALLBACK_DEFAULT: FALLBACK_DEFAULT,
    EVIDENCE: EVIDENCE,
    byKey: byKey,
    familyOf: familyOf,
    isLead: isLead,
    verdictText: verdictText,
    genderCodingOn: genderCodingOn,
    evidenceInfo: evidenceInfo,
  };
})(typeof window !== "undefined" ? window : globalThis);
