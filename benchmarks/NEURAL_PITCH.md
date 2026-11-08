# Neural pitch candidate

`make bench-neural-pitch` scores SwiftF0 0.3.0 (MIT; Nieradzik 2025, arXiv:2508.18440) beside the
shipped adaptive Praat AC track (#1279). It is a benchmark only and changes no shipped analysis.
The candidate comes from the benchmark-only `pitch-bench` dependency group, which the target
installs on top of the `neural` extra; `uv.lock` pins the wheel by hash and the harness refuses a
`model.onnx` whose SHA-256 differs from the one in `benchmarks/neural_pitch.py`.

- Every recording is loaded as the analysis pipeline loads it (16 kHz), and both methods are
  scored with the PTDB-TUG REF frame metrics on the same 10 ms frames. Candidate frames are voiced
  at confidence 0.5 or more; `candidate_ungated` keeps its pitch on every frame so octave and fine
  error can be read on frames its voicing gate drops.
- `hybrid` keeps the baseline's voicing frame for frame and lets SwiftF0 choose the octave: each
  baseline-voiced value becomes `baseline × 2^k`, k in {-1, 0, +1}, the k closest in cents to
  SwiftF0's ungated pitch on that frame (`benchmarks/pitch_hybrid.py`). By default the rule has no
  tolerance and ignores SwiftF0's confidence; `--hybrid-tolerance-cents C` moves the octave only
  when the moved value lands within C cents of SwiftF0, and `--hybrid-min-confidence P` only on
  frames where SwiftF0's confidence is P or more. The rule is written into the results.
- References: the 24 PTDB-TUG gold-standard rows (downloaded on first use; `--no-ptdb` skips
  them), and local takes passed as `--take ID=PATH`, labelled by wide fixed-range (60–600 Hz)
  Praat AC and CC agreement within 50 cents (`--agreement-cents`). Frames where AC and CC
  disagree, or only one is voiced, are ambiguous and left out. The labels come from Praat, so
  fine error and voicing on takes favour the Praat baseline; octave error is the comparison they
  support.
- `--world` adds the 56 `world-resynth` rows against their imposed F0, with tables pooled by
  contour and by source; `--vocadito` adds the 40 Vocadito excerpts against their corrected F0,
  with a table per excerpt ([PITCH_REFERENCES.md](PITCH_REFERENCES.md)).
- `--segment ID:LABEL:START-END` lists every frame of a window (label, baseline, candidate) for a
  close reading, such as a glide. `--runs` (default 3) repeats each method for the wall-time
  columns, reported as seconds per second of audio.
- Results go to `benchmarks/.artifacts/neural-pitch/<timestamp>-<shortsha>/{results.json,summary.md}`.
