# Changelog

## Unreleased

### Removed
- `PitchResult.min_p5_hz` retired after its one-cycle compatibility
  window. Use `p5_hz` instead. Stored payloads carrying the legacy
  key still load cleanly — the key is silently ignored.

## Descriptive-framing and structured-uncertainty release

### Framing and summaries
- README, ARCHITECTURE, and QUICKSTART rewritten around descriptive
  tracking against configurable reference bands rather than categorical
  feminine / androgynous / masculine "perception" language.
- Summary prose says cues "fall within the current <band>-labeled
  reference band" rather than "are in the <band> range"; renamed the
  primary formant tile to "Resonance Proxy (Formant Dispersion)" and
  softened pitch / voice-quality tooltips to correlate-not-verdict
  phrasing.
- Per-vowel grouping now carries an explicit English-inspired heuristic
  disclaimer in both the README and the module comment block.

### Pitch distribution statistics
- `PitchResult` gains optional `p5_hz`, `p25_hz`, `p75_hz`, `p95_hz`,
  `iqr_hz`, and `pitch_dynamism_quotient` fields (Leyns 2024). Raw
  min/max `Pitch Range` is demoted to DETAIL when percentile stats are
  present; a new `F0 Distribution` secondary tile renders
  "p5 / median / p95 Hz (IQR X Hz)".

### CPPS parameter alignment
- CPPS averaging windows aligned with the 2026 audit / Buckley, Abur &
  Stepp 2023: `_CPPS_TIME_AVERAGING_WINDOW` 0.02 → 0.01 s,
  `_CPPS_QUEFRENCY_AVERAGING_WINDOW` 0.0005 → 0.001 s. Baselines were
  re-blessed in the same tranche.

### Structured per-metric uncertainty
- New `MetricEvidence` record on `AnalysisResult.metric_evidence` keyed
  by metric name ("pitch" / "resonance" / "voice_quality"), with a
  four-level confidence ordinal
  (`high` / `moderate` / `low` / `unavailable`) and token reason codes
  (`low_snr`, `high_f0_burg_instability`, `source_filter_coupling`,
  `sample_rate_below_16khz`, `insufficient_usable_formants`,
  `high_f0_suppression`, `correction_failed`,
  `voice_quality_extraction_failed`).
- Populated by `_build_metric_evidence`, a sibling of
  `_build_measurement_warnings` driven by the same measurement
  conditions. Warnings remain human-readable prose; evidence is the
  structured view surfaced in the dashboard, CLI, and HTML report.
- `MetricDisplay.extras` widened to `dict[str, object]` so confidence
  state can travel alongside legacy string entries; the web payload now
  includes a top-level `metric_evidence` field.
- CLI primary-metric labels gain a `(… confidence)` suffix when
  evidence is below "high"; the HTML report shows a muted
  `[… confidence]` badge next to gauge and spectrum headers.
- `generate_summary` appends a compact "Measurement confidence:" line
  naming any degraded metrics and rendering token reasons through a
  shared display table.

### Low-SNR warning rewording
- The low-SNR measurement warning now ranks measurement robustness
  explicitly: pitch most robust, whole-recording resonance cautionary,
  voice-quality and HNR most biased. Old "pitch and formant measures
  remain usable … voice-quality and HNR may be biased" two-way split is
  retired.

### Per-vowel coverage evidence
- New `PerVowelEvidence` record on `PerVowelFormantAnalysis.evidence`
  with segment count, vowel class count, mean stability, and the
  vowel-classification language model name.
- Populated by `extract_per_vowel_formants`; surfaced in the summary
  prose (with an explicit "Narrow coverage:" prefix when
  `vowel_class_count < 3` on multi-second recordings) and as a
  structured `per_vowel_coverage` DETAIL tile in the metric registry.

### Benchmark normalization
- `benchmarks.compare._normalized_result_payload` now strips
  `metric_evidence` and `formants.per_vowel.evidence` alongside the
  existing `estimated_snr_db`, `vowel_segments`, and `vowel_summaries`
  entries so descriptive fields don't gate CI.
- Baselines re-blessed: `public-seed-v15` and `sustained-vowel-v14`
  replace the `-v14` / `-v13` bundles respectively.

### Explicitly deferred
- Goal-profile architecture, F0–spectral-tilt coherence,
  sibilant /s/ CoG, ONNX Runtime inference, WeSpeaker speaker
  embeddings, ABI, LTAS measures, composite continuous femininity /
  masculinity scoring, and benchmark analysis-mode split are all filed
  as follow-up GitHub issues (#100–#108).
