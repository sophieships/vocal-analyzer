# Measurement method versions

`AnalysisResult.analysis_method_version` identifies the numerical definition separately
from the job storage `schema_version`. New analyses snapshot
`engine/method_versions.py:ANALYSIS_METHOD_VERSIONS`, a map from serialized
measurement field name to string version. A missing field, missing map key, or a
legacy payload without this property means `"1"`. A string applies globally;
new methods should use the map so unrelated measurements remain comparable.
Use an exact dotted path when a field name is shared by distinct estimators (for
example `formants.per_vowel.aggregate.f1_median`). Lookup prefers that exact path
then the final field name. Leaf keys apply to all matching paths and should only
be bumped when all those estimators change. Headline aliases resolve to their
stored measurement fields.

Increment the affected field's integer string whenever formulas, correction terms,
filtering, frame selection, or aggregation change its numerical meaning. Include
derived measurements affected by the change (for example residual H1* and coherence
when their underlying H1* measurement changes). Do not bump for labels, display
units, serialization shape, or implementation refactors preserving the estimator.
Document the scientific change and version bump in the same PR. Never relabel old
results with today's map. Unchanged methods in the initial map remain implicitly 1.

Stamps can depend on the analysis configuration. With the formant-ceiling search on
(`optimize_formant_ceiling`, the default), analyses stamp
`formants.formant_dispersion_hz` and `formants.vtl_cm` as `"2"` and
`formants.f1_median`–`f3_median` as `"3"`: the search gained a plausibility floor and
an identity-continuity cost (#484), which changes the selected ceiling on some
recordings. Corridor-off results are numerically unchanged and keep version 1. F1–F3
skip `"2"` because it already marks per-vowel medians substituted for unavailable
whole-recording formants, which still takes precedence.

The browser runtime runs the same Python engine, so its results carry the same
stamps. Its reports also carry `runtime_sha256`, the SHA-256 of the application
package that produced them; native reports have no such field, so browser and
native results stay distinguishable.

Persistence retains the original version. Session headline indexes cache it with the
values. Python resolves it once per headline metric
(`summaries/presentation.py:headline_method_versions`): reports and session listings
carry `method_versions`, a map from each headline key to its version, and the browser
runtime reads the map its report stored at analysis time. Clients compare those
strings and never resolve field paths themselves. Compare marks only the affected
headline deltas unavailable. Studio history names the headline metrics that changed.
Home's trend breaks only the affected metric's line at a version boundary and labels
it ("Resonance measurement corrected"). CLI history and comparison also identify
changed measurements. Same-version values remain continuous. Provenance comes only
from these stamped versions, never from dates, so imported recordings, delayed
updates and offline clients stay correct. A version mismatch is not evidence of
progress or regression.

Benchmark baseline rows explicitly record the producing version, including version 1
on pre-versioning committed baselines (no numerical reblessing). Baseline comparison
reports a method mismatch as a warning and still applies every tolerance check, so a
method change that moves a value past tolerance fails until the baseline is reblessed.
Review scientific drift before generating and blessing
new versioned baselines. Normalization preserves method metadata.

## Chunked CPPS

Recordings with more than 5,000 CPPS frames (10 s) compute CPPS a chunk of frames at a
time instead of from one whole-recording cepstrogram, so its memory no longer grows
with duration. This refactor preserves the estimator, so `cpps_db` keeps its version.
The frame count and first frame time are Praat's, computed from the original sound as
"To PowerCepstrogram" computes them. The 10 kHz resample and the pre-emphasis are
Praat's own, so every window reads the samples of the whole-recording analysis.
Chunks overlap by more frames than the 10 ms time smoothing reaches. Shorter
recordings still use Praat's whole-recording analysis unchanged.

When the resample has an even sample count, every window start falls halfway between
two samples. Praat's whole-recording choice is then decided per frame by
floating-point rounding, and the choice differs between builds: native arm64 fuses the
frame-time multiply-add, while WebAssembly and x86-64 do not. Chunks always take the
later sample, the direction of Praat's rounding rule. This tie resolution changes
values only below stored precision and is an implementation detail. It never needs a
version bump.

`python -m benchmarks.cpps_parity` is the parity gate for changes to this computation.
It runs the chunked computation on every recording, at the production chunk size and a
small one. Each recording must match Praat's frame count and first frame time, and its
mean per-frame CPP must be within 0.005 dB of Praat's.
