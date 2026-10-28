import type { LayoutBlock } from '../application/generated';
import type { Preferences } from '../prefs';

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

export function practiceLayoutBlocks(prefs: Preferences | null) {
  var saved = prefs && prefs.layout && prefs.layout.practice;
  var blocks = saved && saved.length ? saved : DEFAULT_PRACTICE_LAYOUT;
  return blocks.map(function (b) {
    var out: LayoutBlock = { id: b.id, type: b.type };
    if (b.fields && b.fields.length) out.fields = b.fields.slice();
    return out;
  });
}
