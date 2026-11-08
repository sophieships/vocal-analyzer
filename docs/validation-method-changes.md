# Method changes that affect evidence

Measurement-method changes that move stored numbers or a model's evidence tier.
The evidence tiers themselves are in [validation.md](validation.md).

- Corrected H1-H2 and H1-A3 use the DC-normalized conjugate-pole response of Iseli,
  Shue & Alwan (2007), Eq. 1 (DOI 10.1121/1.2697522), at the 16 kHz preprocessing
  rate (#526). Tests check it against an independent polynomial transfer function
  at 16, 22.05, 44.1 and 48 kHz; that validates the correction arithmetic, not the
  formant estimates it uses.
- The PVQD perception model was retrained on method-2 features as
  `pvqd-perception-v2` (#560). The feature vector (`perception-feature-vector-v2`)
  drops residual H1*, which is no longer measured. Training features come from
  the `pvqd-pilot` suite with the formant ceiling search on, as analyses run by
  default; v1 was trained with it off. The artifact's `method_versions` lists
  the method version of the 10 measurements behind the features, including
  formant dispersion and VTL, whose versions record whether the ceiling search
  ran. The runtime refuses results measured with other versions
  (`incompatible_model`), so analyses run with the ceiling search off get no
  rating. On the same grouped held-out split as v1 (296 files, 60 test files,
  seed 0), macro MAE fell from 11.515 to 11.181 and macro R² rose from 0.483
  to 0.521. Per-target MAE: severity 13.634 to 13.673, roughness 9.157 to
  8.711, breathiness 12.074 to 11.941, strain 11.194 to 10.401. The 30 dB SNR
  refusal threshold is unchanged.
- The reduced-order formant retry (#878, #1120) stamps other method versions on
  all 10 pinned measurements: 3 for corrected H1-H2, H1-A3, dispersion and VTL,
  6 for per-vowel aggregate F1-F3 and 4 for the per-vowel evidence counts and
  stability. The `pvqd-perception-v2` artifact (schema
  `pvqd-voice-quality-artifact-v2`, #1128) lists those versions in
  `experimental_method_versions`. A result whose stamps differ from
  `method_versions` only by those versions gets a prediction with evidence
  status `experimental`; any other difference is refused with
  `incompatible_model`. Coefficients and `model_version` are unchanged.
  The model's features are identical in value on every real recording
  measured, because the retry ran on none of them: 0 of the 505 pilot analyses
  in #1119 (350 S1 analyses, 132 S4 fixtures, 23 degraded speech controls) and
  0 of the 296 rated PVQD files in #1129 phase 0 (275 predictions, 21
  `low_signal_quality` refusals). The per-fit trigger parked in #1127 runs the
  retry on 1 of the 23 controls and changes none of its acoustic values. The
  retry runs only when every plausible original-order fit has an F2 or F3
  median bandwidth above 600 Hz, the sign of a broad surplus pole in that slot,
  and a value changes only when the fit with one fewer pole pair wins the
  ranking, which removes that pole; it ran on 44 of 96 synthetic klattwerk
  anchors. The label is experimental because no recording measured with the
  retry has a human rating.
- `pvqd-perception-v3` (#1053) is trained on the 16 kHz features production
  computes; v2 was trained on 44.1 kHz features. The feature vector
  (`perception-feature-vector-v3`) enters two counts as rates per second of
  recording: `whole_voiced_frames_per_second` and
  `per_vowel_segments_per_second` replace the voiced-frame and vowel-segment
  counts. PVQD recordings last 4–71 s. On three app takes of 4–6 minutes the
  raw counts were 2 to 5.5 times the training maximum, and v2 predicted 100 for
  11 of their 12 ratings; v3 predicts severity 36–64 on the same takes. The 5 rated recordings the reduced-order retry measured
  (LA9004, NYU1025, PT033, PT060, SJ4006) are in the training set and listed in
  the report; the retry stamps stay experimental. On the same grouped held-out
  split as v2 (296 files, 60 test files, seed 0, one deterministic fit), macro
  MAE fell from 11.181 to 11.063 and macro R² rose from 0.521 to 0.535.
  Per-target MAE: severity 13.673 to 13.127, roughness 8.711 to 8.734,
  breathiness 11.941 to 12.063, strain 10.401 to 10.327. Five-fold grouped
  cross-validation over all 296 files moved the other way, macro MAE 10.669 to
  10.913 and R² 0.552 to 0.532; a refit with the raw counts on the same 16 kHz
  features gives 10.890 and 0.533, so most of that change comes from the
  16 kHz features. The `pvqd-pilot` corridor-on leg compares the predictions
  with a 5-point tolerance per rating.
- The formant-ceiling search fix (#484) changed method versions for corridor-on
  formants (`docs/design/measurement-methods.md`). Its baseline is
  `sustained-vowel-corridor-on-v1`; the evidence for that bless is in
  `benchmarks/baselines/deltas/sustained-vowel-corridor-on-v1-bless.md`.
