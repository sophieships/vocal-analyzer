# Pitch references: WORLD-imposed contours and Vocadito

Two suites score the shipped 10 ms pitch track with the PTDB-TUG frame metrics
(`benchmarks.validation.pitch_frame_metrics.pitch_reference_metrics`: voiced/unvoiced
agreement, 20% gross error, octave error, fine bias, MAE and RMSE, missing and false-voiced
rates). The reference is sampled at the track's frame times by nearest reference frame. The registry baselines are
`world-resynth-v1-imposed-f0` and `vocadito-v1-corrected-f0` (Mac-blessed); they gate each row's
whole-recording metrics. No frame-metric thresholds are set, so `benchmarks.run` records
`result.pitch_reference` per row for the report without gating it, and
`make bench-neural-pitch NEURAL_PITCH_ARGS="--world --vocadito --no-ptdb"` scores SwiftF0 and the
hybrid beside the shipped path on the same rows ([NEURAL_PITCH.md](NEURAL_PITCH.md)).

## `world-resynth` (#1378)

56 rows: 7 source recordings × 8 contours, generated on demand by
`benchmarks.validation.world_resynth` (`generated://vocal-analyzer/world-resynth-v1`).

- Sources are suite recordings under free or attribution licences: CMU ARCTIC bdl, rms, slt and
  clb `a0001` (`public-open`), Thorsten `4dd341` (CC0, `public-open`) and the SpAA-LAB female and
  male /a/ (CC-BY-4.0, `sustained-vowel`). Each WAV keeps its source's licence; none is committed.
- Each source is resampled to 16 kHz and analysed with WORLD (Harvest 60–600 Hz, CheapTrick, D4C,
  5 ms frames). The authored contour replaces F0 on the frames Harvest found voiced; other frames
  stay unvoiced. `u` runs 0 to 1 from the first to the last voiced frame.
- Contours: flat 250, 275 and 300 Hz; log glides 200→320 and 320→200 Hz; 275 Hz with 150 ms of
  every 500 ms forced unvoiced; five note steps 220, 294, 247, 311, 262 Hz; and an arch
  200→320→200 Hz with 5.5 Hz vibrato of ±1 semitone.
- The provenance sidecar records the imposed F0 and its frame times, the source entry and its
  SHA-256, the WORLD parameters and the output SHA-256. Regeneration is byte-identical; the 56
  WAVs had the same SHA-256 on macOS arm64 and in a Linux x86_64 container (glibc 2.36).
- The signal is vocoded, so WORLD artefacts are part of what a row measures. Harvest's voicing
  runs into some consonants that the vocoder renders as noise, which inflates the missing rate
  on read-speech sources.
- Generation needs `pyworld-prebuilt` from the benchmark-only `pitch-bench` group:
  `uv run --group pitch-bench python -m benchmarks.download --suite world-resynth`.

## `vocadito` (#1378)

40 unaccompanied singing excerpts from 29 singers (Bittner et al. 2021, Zenodo 5578807,
CC-BY-4.0, one 58 MB ZIP pinned by SHA-256). The reference is the musician-corrected pYIN F0 CSV
for each excerpt, read with its own timestamps (256-sample hop at 44.1 kHz); 0 Hz marks no F0.
The note annotations are not used. The ZIP adapter extracts each `vocadito_N_f0.csv` beside its
WAV, and normalisation copies it next to the 16 kHz file.
