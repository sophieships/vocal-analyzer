# Gold-standard comparison

The `gold-standard` suite's anchors, from [BENCHMARKS.md](../BENCHMARKS.md).

What each anchor shows is in [docs/validation.md](../docs/validation.md#externally-anchored); corpus
licenses are in `benchmarks/validation/CORPUS_SOURCING.md`. Mechanics a contributor needs:

- **PTDB-TUG pitch** (24 rows, six female and six male speakers, two utterances each from `sa`,
  `si` and `sx`): the adapter downloads only the selected MIC WAVs and REF `.f0` sidecars.
  `expected_values` hold REF-derived `pitch.mean` and `pitch.median`. Comparison adds frame-level
  REF metrics (voiced/unvoiced agreement, 20% gross pitch error, fine bias/MAE/RMSE, octave error,
  missing and false-voiced rates), sampling the analyzer track at the REF 10 ms cadence and
  center-aligning it to the REF frame count. The `pitch.mean` tolerance is wider than
  `pitch.median` because the mean is more sensitive to short octave errors.
- **CMU ARCTIC EGG pitch** (30 rows `arctic-egg-{bdl,jmk,slt}-<utterance>`, ten utterances per
  speaker, the first four being the public-seed continuity utterances): the rows analyze the same
  0.95 release WAVs as public-seed and score them against the committed EGG F0 tracks in
  `benchmarks/validation/arctic_egg_reference_v1.json`, so a run downloads only the 0.95 archives.
  `uv run python -m benchmarks.validation.arctic_egg_derive --out <dir>` regenerates the tracks
  from the Festvox WAVEGG originals (about 1.1 GB) and writes a channel, alignment, delay and
  pitchmark audit to `<dir>`. Masked frames (where dEGG cycle F0 and Praat on the EGG disagree,
  or only one is voiced) are left out of the frame metrics.
- **SpAA-LAB formants** (`gold-standard-spaa-{female,male}-{a,e,i,o,u}`): review-pinned
  whole-recording F1–F3 medians from the `sustained-vowel-v15-clean-provenance` run. They are
  reproducibility anchors; `sustained-vowel` stays the continuity baseline.
- **KlattGrid formants** (12 rows under `synthetic_formants`, /a/ and /i/ across F0 bands and
  formant intervals): `expected_values` are the known targets. Gold-standard formant tolerances are
  widened suite-wide to 120/180/220 Hz for F1/F2/F3, so they also apply to the SpAA-LAB rows.
- **Synthetic voice quality** (3 seeded-noise /a/ rows under `synthetic_voice_quality`): relation
  checks require the clean row to keep CPPS and HNR above the breathy and rough rows. Local jitter
  and shimmer are compared with a frozen openSMILE eGeMAPSv02 export; the CPPS seed remains a
  continuity fixture until a VoiceSauce or COVAREP-style export exists
  (`benchmarks/validation/VOICE_QUALITY_OFFLINE_EXPORT.md` defines the CSV shape).
