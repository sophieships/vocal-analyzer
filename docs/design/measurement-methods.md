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
derived measurements affected by the change (for example coherence when its
underlying measurement changes). Do not bump for labels, display
units, serialization shape, or implementation refactors preserving the estimator.
Document the scientific change and version bump in the same PR. Never relabel old
results with today's map. Unchanged methods in the initial map remain implicitly 1.

All saved `pitch.*` fields except range are version `"2"`, including effective
bounds, voicing, percentiles and semitone spread. Version 1 used Praat
autocorrelation. Version 2 uses the Rust probabilistic tracker with a 55 Hz
high-pass, silence and rumble gates that follow the loudest frame, selective noise suppression for autocorrelation, 50 ms windows (extended at the lowest floors for two periods
and four samples), 10 ms hops and exact Viterbi decoding. The adaptive
60–700 Hz pass still narrows to 0.75 × Q1 and 1.5 × Q3, clamped to that
range. Fewer than four voiced frames use 75–600 Hz. Explicit bounds and
disabled adaptation use one pass. These branches share the same stamps.

`pitch.range` is version `"3"`. Like version 2 it subtracts the 5th percentile of the voiced F0
frames from the 95th, using NumPy's linear interpolation and rounding the span to
0.1 Hz. Version 1 subtracted the lowest voiced frame from the highest.

Stamps depend on the code and the analysis settings, never on the branch one recording
takes through the code (ADR 0013). Two settings choose formant stamps. With the corridor
formant-ceiling search (`optimize_formant_ceiling`, the default, with no fixed
`max_formant`), every measurement read from the selected fit carries the stamps in
[Corridor ceiling search](#corridor-ceiling-search). With the search off or a fixed
ceiling, the fields keep the corridor-off versions this section lists. In the `per_vowel`
formant mode the flat `formants.f1_median`–`f3_median` aliases hold the per-vowel
aggregate and carry its stamp.

The saved Rust kernels run on mono PCM via PyO3 or a disposable WebAssembly
instance. The probabilistic pitch contour selects voiced frames, excludes
voiced sibilant candidates and supplies pulse-search periods. These stamps
apply with either ceiling setting.

| Measurement | Version |
| --- | --- |
| Voiced frame count, including the flat alias | 2 |
| Canonical sibilant moments | 5 |
| Wide-band moments, sibilant segment count and duration | 2 |
| Raw H1–H2 and its `spectral_tilt` alias | 2 |
| Local jitter and shimmer, mean HNR, mean intensity | 3 |
| CPPS, LTAS alpha ratio, Hammarberg index, spectral slope and effective bandwidth | 2 |
| Estimated SNR, noise floor and voiced level stability | 2 |

Local jitter uses cross-correlation pulses from the saved pitch track. For
shimmer, each window extends halfway from a pulse to its neighbors.
An 8× Kaiser-windowed sinc interpolator refines the sampled maximum and
minimum. Their difference gives the cycle amplitude. Local shimmer is the
mean absolute change between neighboring amplitudes divided by their mean,
in percent. Harmonic peaks come from the recording FFT, with corrections
evaluated at 16 kHz. The LTAS averages linear power in 100 Hz bands and uses
overlapping windows on long signals. The intensity contour uses a Kaiser
window of 6.4 periods, stepped by 0.8 periods. Vowel detection samples it
at a 75 Hz floor.

### Passage vowels

The installed adapter requests CTC alignment for English `passage_text` with the pinned int8
model and CMUdict in the model cache. It makes no downloads. `ctc_wav2vec2` alone aligns the
transcript and supplies no passage baseline. The alignment layer identifies the actual
backend. The original transcript remains separate.

`reading_vowels` version 2 aligns only the Whisper transcript. Keep ordered matches to the
supplied passage after case and edge punctuation normalization. A phone midpoint must fall
inside the matched Whisper word. Edited transcripts, missing alignments and heuristic nuclei
supply no new evidence. Re-analysis without the aligner preserves verified medians and their
original settings and versions. Ordinary vowel charts can still use heuristic nuclei.

Take medians of complete ordered Burg F1–F3 triples by ARPAbet vowel and lexical stress.
Choose the first three saved readings with at least five verified tokens across three labels,
matching passage ID, formant ceiling, ceiling search, mode and formant, alignment and reading
method versions. Sort by recording time and session ID from the current goal's selection time
(Unix seconds). Startup dates an existing undated choice once. Recompute on read so deletion
or restoration can change the first three.

For each label common to all four readings, compute the component medians of the three
baseline triples. A label's shift is the mean of the three natural log ratios to those medians.
Average the shifts with equal weight per label. For each baseline take compute its own shifts
and mean on the same labels. The threshold for one label is its largest absolute baseline
shift. The headline threshold is three times the largest absolute baseline mean to account
for correlated changes. Floor both thresholds at 0.015. Display `100 × expm1(shift)` only
when the absolute shift exceeds its threshold. Whole-recording methods keep their versions.

### Additive fields (`sibilants.wide_band` and `resonance_scale`)

- **`sibilants.wide_band`:** Measures the same four spectral moments over 1–11 kHz
  (`band_low_hz`, `band_high_hz`) on the same accepted frames at the recording's native sample
  rate when the source rate is at least 22,050 Hz (detection and canonical 1–8 kHz moments
  still run on the 16 kHz sound). Stamped `"2"` under exact paths
  (`sibilants.wide_band.center_of_gravity_hz`, etc.) so leaf keys do not match them. Additive;
  `schema_version` stays `"2"`.
- **`resonance_scale`:** Secondary harmonic-envelope template estimate alongside canonical
  formant dispersion. Its six fields use the Rust bulk fit and are stamped `"3"` under exact paths
  (`resonance_scale.scale`, etc.); see [`resonance-scale.md`](resonance-scale.md). Additive;
  `schema_version` stays `"2"`.

## Corridor ceiling search

A fixed ceiling must be between 1,000 and 16,000 Hz, inclusive.
Rust Burg LPC resamples to twice each ceiling with a Kaiser-windowed FIR
filter and fits 50 ms Gaussian windows every 10 ms. Missing poles stay
undefined. The timeline (`timeline_burg_f1_f3_v1`) and per-vowel summaries
sample the selected track. The corridor search ranks fits over a grid of ceilings. The
surplus-pole retry also evaluates one fewer pole pair when the original
order's coarse winner has any F1–F3 median bandwidth above 600 Hz. The default original
order is five pole pairs; the additional order is four. A broad fitted resonance can
occupy an F1–F3 slot between the source's resonances, displacing their indices on
strongly tilted synthetic vowels. Reducing the fitted order gives the selector a
candidate without that extra pole.

Each order uses its own plausible coarse-candidate consensus for its existing
refinement or rescue pass and its final identity cost. The final ranking
retains every evaluated fit. Ranking keeps the existing squared,
median-normalized F1–F3 roughness, missing-frame penalty,
plausibility floor, identity cost and bandwidth cost. Ties prefer the lower
ceiling, then the original order. The winning Burg object supplies every
downstream formant measurement, except the whole-recording F4 where the
[four-formant refit](#four-formant-f4-refit) is adopted. Whole-recording dispersion remains the fitted
slope over the available F1–F4 medians, with at least three usable formants, and
Apparent tract length remains its existing unit conversion. With fewer than two voiced frames, or
when no candidate succeeds, the pitch heuristic chooses the ceiling.

Whether the retry ran, whether the search chose the ceiling and whether F4 came
from the [four-formant refit](#four-formant-f4-refit) depend on the recording, so
they never change a stamp (ADR 0013). The formant result records them as
`formants.reduced_order_search_ran`, `formants.ceiling_search_ran` and
`formants.f4_refit_adopted`; results stored before 22 Nov 2026 have none of them.

The two columns cover fixed or disabled ceiling search and automatic search.
Whole-recording measurements include their flat aliases. In per-vowel mode
the flat F1–F3 aliases take the aggregate version. Versions through 12 were
previously used for F1–F3 across the two modes, including branch-specific
stamps, so the four current combinations use distinct higher numbers.

| Stored measurement | Search off | Search on |
| --- | ---: | ---: |
| Whole-recording F1–F3 | 13 | 14 |
| Per-vowel aggregate F1–F3 | 15 | 16 |
| Whole-recording F4 | 7 | 8 |
| Dispersion and apparent tract length | 8 | 9 |
| Whole-recording and per-vowel ceilings | 6 | 7 |
| Per-vowel segment count, vowel-class count and mean stability | 8 | 9 |
| Per-vowel segments and class summaries, including timing and labels | 6 | 7 |
| Corrected H1–H2 and H1–A3 | 7 | 8 |
| F0/tilt coherence score and classification | 6 | 7 |

The segment gate, stability weights, class assignment and merging all depend
on the selected formant tracks, so the per-vowel changes include their coverage
and interval summaries. Corrected harmonic differences use the winning fit's
frequencies and bandwidths; F0/tilt coherence uses corrected H1–H2. The stored
timeline and transcript-segment formants also reuse that fit and carry its
analysis provenance. Raw H1–H2, CPPS, HNR, LTAS measures, jitter, shimmer and
pitch use extraction paths independent of the ceiling search. The Rust CPPS kernel smooths the detrended cepstrum on a 2 ms grid.
The [chunked Praat reference](chunked-cpps.md) remains a benchmark oracle.

The packaged [PVQD v4 model](../validation-perceptual-models.md) requires
the search-on methods. The training report lists the six recordings where
the reduced-order search ran and records no adopted F4 refits. Both branches,
missing diagnostics and imputed inputs carry experimental prediction evidence.

In benchmark evaluation of the 600 Hz coarse-winner retry trigger, the retry
ran on 5 of 296 PVQD recordings and changed 1 of 505 speech/control analyses;
on synthetic klattwerk anchors, retry triggers rose from 44 to 55 of 96 while
holdout-render triggers stayed at 44 of 81.

## Transcription and alignment metadata

- **Word confidence (`probability`):** Whisper word entries carry `probability` (`0..1`,
  rounded to three decimal places) when available. No acoustic measurement reads it, so it
  carries no method version; older transcripts, aligner outputs, and user edits omit it.
- **Word joining (`joins_previous`):** Words Whisper emits without a leading space carry
  `joins_previous: true` so rendered text joins them without a space (omitted in
  non-space-delimited scripts such as Chinese, Japanese, Thai, Lao, Burmese, and Cantonese).
  Carries no method version.
- **Transcription provenance (`TRANSCRIPTION_METHOD_VERSIONS`):** `TranscriptResult` records
  `model_name`, `backend_name`, `method_version` (`engine/method_versions.py`), and `language`
  across `faster-whisper`, `mlx`, and the gated browser `whisper.cpp` candidate
  (`web/app/inference/transcription-contract.ts`). `check_word_intervals` requires finite,
  ordered recording-relative intervals (`0 <= start <= end`); failing backends fail the
  transcription step. Older transcripts and user edits omit `method_version` and `language`.
- **Phone alignment (`ALIGNMENT_METHOD_VERSIONS`):** `AlignmentResult.metadata["method_version"]`
  records the backend's version. `ctc_wav2vec2` is version `2`: recordings over 30 s are
  decoded in overlapping ≤ 30 s windows stitched into one emission matrix before a single
  trellis alignment (`engine/ctc_alignment.py`), whereas recordings ≤ 30 s match version `1`.

## Four-formant F4 refit

A five-formant Burg fit sometimes puts a broad pole in the F4 slot and reports
the real F4 as F5. When the corridor search's winner has five formants
and is plausible, the search checks it for that pattern over the voiced frames
where each formant is in band:

- the median F4 bandwidth is above 900 Hz and the median F5 bandwidth is at
  most 600 Hz, and
- the median F4 is at most 850 Hz above the winner's F3 median, or the median
  F4 bandwidth is at least 1,100 Hz.

On a match it fits four formants at the same ceiling, reusing a cached fit when
the reduced-order search already made one. The refit's F4 replaces the
winner's F4 when the refit is plausible, its F1–F3 medians are within the
identity limit (a factor of 1.25) of the winner's, its median in-band F4 is
above the winner's F3 median, and its median in-band F4 bandwidth is narrower
than the winner's. The winner still supplies F1–F3, the
per-vowel formants, the timeline, the transcript-segment formants and corrected
H1–H2 and H1–A3; `PreparedFormantAnalysis.f4_formant` holds the refit and
`formant_for(4)` returns it. The thresholds were chosen on the Hillenbrand
vowels ([validation-method-changes.md](../validation-method-changes.md)).

The refit is part of the search estimator, so it raised the search's F4 version
to 4 and its dispersion and apparent tract length versions to 5 for every recording
([Corridor ceiling search](#corridor-ceiling-search)). A rejected or untried
refit leaves the values as the search without it would. The formant result
records an adopted refit as `formants.f4_refit_adopted`.

## Stored provenance

The browser and installed app share Rust estimators and method versions.
Browser reports identify `vocal-core-wasm` in `provenance.runtime.runtime_id`.
The pinned module’s SHA-256 is stored in `runtime_manifest_sha256` and the
release digest in `application_sha256`. A change to either invalidates the
browser’s saved first-stage checkpoint. See [ADR 0004](../adr/0004-provenance-stamp.md).

Persistence retains the original version. Session headline indexes cache it with the
values. Python resolves it once per headline metric
(`summaries/presentation.py:headline_method_versions`): reports and session listings
carry `method_versions`, a map from each headline key to its version, and the browser
runtime reads the map its report stored at analysis time. Clients compare those
strings and never resolve field paths themselves. Compare marks only the affected headline deltas unavailable. Recordings history
names the headline metrics that changed. Progress's trend breaks only the
affected metric's line at a version boundary and labels it
("Resonance measurement corrected"). CLI history and comparison also identify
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
