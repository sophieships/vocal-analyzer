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
skip `"2"` because it marked per-vowel medians substituted for unavailable
whole-recording formants before #709.

Per-vowel aggregates `formants.per_vowel.aggregate.f1_median`–`f3_median` are version
`"4"` (#709). Merging a vowel segment nested inside another one subtracted more than
the nested segment's length from the merged duration, which could go negative, and
the stability-times-duration weighted mean then left the range of the segment values.
Merged durations are now the length of the union of the merged intervals, and the
weighted mean leaves out segments with a non-positive weight. When whole-recording
formants are unavailable, F1–F3 hold these per-vowel medians and are stamped `"4"`,
which takes precedence over the ceiling-search stamp; older results stamped `"2"`
hold the pre-#709 medians.

The per-vowel evidence fields `formants.per_vowel.evidence.segment_count`,
`vowel_class_count` and `mean_stability` are version `"3"`: they are computed through
the voicing gate, whose tie decision changed (#595). The sibilant spectral moments
`center_of_gravity_hz`, `spread_hz`, `skewness` and `kurtosis` are version `"4"`: a
candidate frame must also have a 1–8 kHz spectral flatness of at most 0.45, so
broadband noise no longer counts as frication (#565). They were version `"3"` after
the same voicing-gate change (#595) and version `"2"` from fixed 1–8 kHz moments on
canonical 16 kHz resampling (#532). The harmonic voice-quality fields `corrected_h1_h2_db`,
`h1_a3_db` and `residual_h1_db` are version `"2"`: the resonator response
correction changed and the residual H1* refit was removed.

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
