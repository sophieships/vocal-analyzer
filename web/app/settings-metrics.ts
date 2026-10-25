// Presentation copy for the editable, composable target metrics. The keys
// match the effective-profile / target_overrides keys.
export const METRICS = [
  {
    key: "pitch",
    label: "Speaking pitch (median F0)",
    help: "Externally anchored to speaking-F0 perception research — the most validated lever.",
    vtl: false,
  },
  {
    key: "resonance",
    label: "Resonance — formant dispersion",
    help: "The canonical, vowel-independent resonance metric (Reby & McComb 2003). "
      + "Vocal-tract length (cm) is the same measurement; pick the unit under Display.",
    vtl: true,
  },
  {
    key: "expressiveness",
    label: "Expressiveness (pitch variation)",
    help: "Pitch standard deviation in semitones — how much your pitch moves while "
      + "speaking. No gendered reference range; the default is a broad continuity "
      + "target that you can reshape for your own goal.",
    vtl: false,
  },
];
