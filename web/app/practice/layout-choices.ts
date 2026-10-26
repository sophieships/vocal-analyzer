// Canonical practice block list (catalog order) for layout PATCHes when the
// user has no saved practice layout yet.
export const DEFAULT_PRACTICE_LAYOUT = [
  { id: "exercise_select", type: "exercise_select" },
  { id: "ring", type: "ring", fields: ["f0"] },
  { id: "target_band", type: "target_band" },
  { id: "trace", type: "trace" },
  { id: "summary", type: "summary" },
];
export const GAUGE_CHOICES = [
  { key: "pitch", label: "Pitch", fields: ["f0"] },
  { key: "resonance", label: "Resonance", fields: ["formant_dispersion"] },
  { key: "both", label: "Both", fields: ["f0", "formant_dispersion"] },
];
