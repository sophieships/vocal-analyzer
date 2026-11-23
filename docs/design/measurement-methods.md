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

Stamps depend on the code and the analysis settings, never on the branch one recording
takes through the code (ADR 0013). Two settings choose formant stamps. With the corridor
formant-ceiling search (`optimize_formant_ceiling`, the default, with no fixed
`max_formant`), every measurement read from the selected fit carries the stamps in
[Corridor ceiling search](#corridor-ceiling-search). With the search off or a fixed
ceiling, the fields keep the corridor-off versions this section lists. In the `per_vowel`
formant mode the flat `formants.f1_median`–`f3_median` aliases hold the per-vowel
aggregate and carry its stamp.

Corridor-off per-vowel aggregates `formants.per_vowel.aggregate.f1_median`–`f3_median`
are version `"4"` (#709). Merging a vowel segment nested inside another one subtracted
more than the nested segment's length from the merged duration, which could go negative,
and the stability-times-duration weighted mean then left the range of the segment values.
Merged durations are now the length of the union of the merged intervals, and the
weighted mean leaves out segments with a non-positive weight. Older results whose flat
F1–F3 are stamped `"2"` hold the pre-#709 per-vowel medians.

Corridor-off, the per-vowel evidence fields `formants.per_vowel.evidence.segment_count`,
`vowel_class_count` and `mean_stability` are version `"3"`: they are computed through
the voicing gate, whose tie decision changed (#595). The sibilant spectral moments
`center_of_gravity_hz`, `spread_hz`, `skewness` and `kurtosis` are version `"4"`: a
candidate frame must also have a 1–8 kHz spectral flatness of at most 0.45, so
broadband noise no longer counts as frication (#565). They were version `"3"` after
the same voicing-gate change (#595) and version `"2"` from fixed 1–8 kHz moments on
canonical 16 kHz resampling (#532). Corridor-off, the harmonic voice-quality fields
`corrected_h1_h2_db` and `h1_a3_db` are version `"2"`: the resonator response correction
changed.

From 14 Nov 2026 a sibilant result also carries `sibilants.wide_band` (#1467): the same
four moments of the same accepted frames, measured again from the recording at its own
sample rate over 1–11 kHz (`band_low_hz`, `band_high_hz`) and aggregated as the 1–8 kHz
moments are. Detection still runs on the 16 kHz sound, so the frames and every 1–8 kHz
field are unchanged, and the 1–8 kHz moments stay the canonical sibilant fields. The block
is present only when the source rate is at least 22,050 Hz. Its four moments are version
`"1"` under exact paths (`sibilants.wide_band.center_of_gravity_hz` and so on), so the leaf
keys above do not apply to them. The field is additive: older results have no block and
read as before, so the job storage `schema_version` is unchanged.

From 15 Nov 2026 an analysis also carries `resonance_scale` (#1477), a second resonance
estimate beside formant dispersion, which stays the canonical resonance field. Its six fields
are version `"2"` under exact paths (`resonance_scale.scale` and so on);
[resonance-scale.md](resonance-scale.md) describes the estimator, the reasons it is withheld
and what each version means. The field is additive, so the job storage `schema_version` is
unchanged.

## Corridor ceiling search

The corridor search ranks Burg fits over a grid of ceilings and selects one. The
surplus-pole retry (#878, #1129) also evaluates one fewer pole pair when the original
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
downstream formant measurement. Whole-recording dispersion remains the fitted
slope over the available F1–F4 medians, with at least three usable formants, and
VTL remains its existing unit conversion. With fewer than two voiced frames, or
when no candidate succeeds, the pitch heuristic chooses the ceiling.

Whether the retry ran, whether the search chose the ceiling and whether F4 came
from the [four-formant refit](#four-formant-f4-refit) depend on the recording, so
they never change a stamp (ADR 0013). The formant result records them as
`formants.reduced_order_search_ran`, `formants.ceiling_search_ran` and
`formants.f4_refit_adopted`; results stored before 22 Nov 2026 have none of them.

| Stored measurement with the search on | Method from 22 Nov 2026 | Earlier stamps |
|---|---:|---|
| Flat `formants.f1_median`–`f3_median` aliases of the whole-recording F1–F3 | 7 | 3; 5 when the retry ran |
| Whole-recording F1–F3 under `formants.whole_recording` | 7 | 1; 5 when the retry ran |
| Flat F1–F3 aliases in the `per_vowel` formant mode | 8 | 4; 6 when the retry ran |
| Whole-recording F4, including its flat alias | 4 | 1; 2 when the retry ran; 3 before the F4 refit |
| Whole-recording selected ceiling, including its flat alias | 3 | 1; 2 when the retry ran |
| Flat `formants.formant_dispersion_hz` and `formants.vtl_cm` aliases of the whole-recording values | 5 | 2; 3 when the retry ran; 4 before the F4 refit |
| Whole-recording dispersion and VTL under `formants.whole_recording` | 5 | 1; 3 when the retry ran; 4 before the F4 refit |
| Per-vowel aggregate F1–F3 | 8 | 4; 6 when the retry ran |
| Per-vowel selected ceiling | 3 | 1; 2 when the retry ran |
| Per-vowel segment counts, vowel-class counts and mean stability | 5 | 3; 4 when the retry ran |
| Per-vowel segment F1–F3, stability, class, interval boundaries and duration | 3 | 1; 2 when the retry ran |
| Per-vowel class-summary medians, F1/F2 spread, class and count | 3 | 1; 2 when the retry ran |
| Corrected H1–H2 and H1–A3 | 4 | 2; 3 when the retry ran |
| F0/tilt coherence score and classification | 3 | 1; 2 when the retry ran |

Each number is one no build wrote for that field before, so every report analyzed
with the search before 22 Nov 2026 compares as a different method with one analyzed
after it. Stored reports keep their stamps; Re-analyze measures a recording again
with the current methods.

Before the plausibility floor and identity-continuity cost (#484), search analyses
carried the corridor-off stamps. F1–F3 skipped `"2"` because it marked per-vowel
medians substituted for unavailable whole-recording formants before #709.

The segment gate, stability weights, class assignment and merging all depend
on the selected formant tracks, so the per-vowel changes include their coverage
and interval summaries. Corrected harmonic differences use the winning fit's
frequencies and bandwidths; F0/tilt coherence uses corrected H1–H2. The stored
timeline and transcript-segment formants also reuse that fit and carry its
analysis provenance. Raw H1–H2, CPPS, HNR, LTAS measures, jitter, shimmer and
pitch use independent extraction paths and retain their methods.

The packaged PVQD perception model pins the methods of the search. A recording
whose formant result records that the retry ran gets experimental CAPE-V
predictions (severity, roughness, breathiness and strain), because only 5 rated
recordings took the retry (#1128, `docs/validation.md`). Training lists those
recordings in `reduced_order_retry_file_ids`. A recording whose F4 came from the
four-formant refit gets experimental predictions too: none of the 296 rated
recordings adopted it.

The phase-1 C measurements for #1129 found the retry on 5 of 296
PVQD recordings and a method-identity change on 1 of 505 speech analyses.
Anchor stamps increased from 44 to 55 of 96; prior holdout-render stamps
remained 44 of 81. Raw evidence, in the local evidence folder
`2026-10-27-codex-pilot-anchors/` (not in the repository):

- PVQD: `2026-10-27-codex-pilot-anchors/phase-1/C/implementer/R7/20261028T064703Z-6675fa5d/results.json`.
- Speech S1 and controls: `2026-10-27-codex-pilot-anchors/phase-1/C/implementer/R5/full/raw.json`.
- Speech S4: `2026-10-27-codex-pilot-anchors/phase-1/C/implementer/R5/S4-corridor/20261028T063513Z-6675fa5d/results.json`, `2026-10-27-codex-pilot-anchors/phase-1/C/implementer/R5/S4-gold/20261028T063524Z-6675fa5d/results.json`, and `2026-10-27-codex-pilot-anchors/phase-1/C/implementer/R5/S4-public/20261028T063550Z-6675fa5d/results.json`.
- Anchors: `2026-10-27-codex-pilot-anchors/phase-1/C/implementer/R1/20261028T063347Z-6675fa5d/results.json` and `2026-10-27-codex-pilot-anchors/phase-0/R1/20261028T045422Z-bd21615c/results.json`.
- Holdout renders: `2026-10-27-codex-pilot-anchors/phase-1/C/implementer/R4/raw.json` and `2026-10-27-codex-pilot-anchors/phase-0/R4/renders.json`.

Transcript words carry Whisper's `probability` (0..1, to the thousandth) from 2 Nov 2026.
It is a stored field and has no method version: no measurement reads it, and timings
and the words kept are unchanged. Transcripts stored earlier have no `probability`, and
a word an aligner or the person gave has none.

From 4 Nov 2026 a transcript word Whisper wrote without a leading space carries
`joins_previous`: it continues the word before it, and the transcript's text joins the two
with no space. It has no method version for the same reason: timings and the words kept are
unchanged. In a language Whisper writes without spaces (Chinese, Japanese, Thai, Lao,
Burmese, Cantonese) no word carries it. Transcripts stored earlier have no `joins_previous`.

From 4 Nov 2026 a transcript also names how its words were made: `model_name`,
`backend_name`, `method_version` (the backend's entry in
`TRANSCRIPTION_METHOD_VERSIONS`, `engine/method_versions.py`) and `language`, the
Whisper language code it was decoded in. Every backend writes this one shape
(`models/transcription.TranscriptResult`): faster-whisper and mlx in the installed app,
and the browser's whisper.cpp candidate, which no build enables until #1255 admits it
(`web/app/inference/transcription-contract.ts` reads its method version from the
generated catalog). A backend's words must be recording-relative intervals, finite,
`0 <= start <= end` and in start order (`check_word_intervals`); a backend that returns
others fails the transcription step and the report says so. The candidate's own timing
gate is stricter (positive length, no overlap, within the recording). Transcripts stored
earlier, and the person's edited words, have no `method_version` or `language`.

A phone alignment records its backend's entry in `ALIGNMENT_METHOD_VERSIONS`
(`engine/method_versions.py`) as `AlignmentResult.metadata["method_version"]`. The CTC
backend (`ctc_wav2vec2`) is at 2 from 15 Nov 2026: a take over 30 s, which version 1 read
in one model call, is read in overlapping model calls of at most 30 s whose frames are joined
into one emission matrix for the take, and one trellis aligns the whole transcript over it
(`engine/ctc_alignment.py`), so its phone times differ. The transcript's word times are not
read. A take of 30 s or less gets version 1's numbers. No saved analysis ran this backend
before version 2.

## Four-formant F4 refit

A five-formant Burg fit sometimes puts a broad pole in the F4 slot and reports
the real F4 as F5 (#1351). When the corridor search's winner has five formants
and is plausible, the search checks it for that pattern over the voiced frames
where each formant is in band:

- the median F4 bandwidth is above 900 Hz and the median F5 bandwidth is at
  most 600 Hz, and
- the median F4 is at most 850 Hz above the winner's F3 median, or the median
  F4 bandwidth is at least 1,100 Hz.

On a match it fits four formants at the same ceiling, reusing a cached fit when
the reduced-order search already made one. The refit's F4 replaces the
winner's F4 when the refit is plausible, its F1–F3 medians are within the
identity limit (a factor of 1.25) of the winner's, and its median in-band F4
bandwidth is narrower than the winner's. The winner still supplies F1–F3, the
per-vowel formants, the timeline, the transcript-segment formants and corrected
H1–H2 and H1–A3; `PreparedFormantAnalysis.f4_formant` holds the refit and
`formant_for(4)` returns it. The thresholds were chosen on the Hillenbrand
vowels ([validation-method-changes.md](../validation-method-changes.md)).

The refit is part of the search estimator, so it raised the search's F4 version
to 4 and its dispersion and VTL versions to 5 for every recording
([Corridor ceiling search](#corridor-ceiling-search)). A rejected or untried
refit leaves the values as the search without it would. The formant result
records an adopted refit as `formants.f4_refit_adopted`.

## Stored provenance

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
time instead of from one whole-recording cepstrogram, so cepstrogram memory no longer
grows with duration. The whole-recording 10 kHz resample and the per-frame output
array still do. Peak resident memory of a fresh process running `extract_cpps`
(macOS arm64, one run each) fell from 820.9 to 343.7 MB for 120 s of audio and from
1,273.6 to 575.3 MB for 300 s. The frame count and first frame time are Praat's,
computed from the original sound as "To PowerCepstrogram" computes them. The 10 kHz
resample and the pre-emphasis are Praat's own, so every window reads the samples of
the whole-recording analysis. Chunks overlap by more frames than the 10 ms time
smoothing reaches. Recordings up to one chunk still use Praat's whole-recording
analysis, and their values are unchanged.

When the resample has an even sample count, every window start falls halfway between
two samples (a window tie). Praat's whole-recording analysis decides each tie per frame
by floating-point rounding, and the decision differs between builds: native arm64 fuses
the frame-time multiply-add, while WebAssembly and x86-64 do not. Chunks always take the
later sample, the direction of Praat's rounding rule (decided 15 Nov 2026). Replaying
Praat's per-frame choice reproduces Mac Praat exactly, but costs about 40 % more CPPS
time on those recordings and needs platform detection.

So on tie recordings longer than one chunk the stored value can change in the second
decimal. Measured on macOS arm64: RAVDESS actor 2 repeated to 10.9 s, 5.68 → 5.69 dB;
a 60 s synthetic Klatt vowel, 21.37 → 21.40 dB; pitch-shifted speech resynthesis at
60 s, −0.006 dB in the mean. Recordings without ties do not change.

On voice recordings the tie effect varies from frame to frame with the signal and
mostly averages out. Pure tones and constant input are the known exception: every
frame meets the tie at the same signal phase, so the difference does not average out.
A 60 s sine at 255 Hz moves +0.573 dB (9.36 → 9.93), a 60 s sine at 180 Hz +0.202 dB
(8.65 → 8.85), and 12 s of constant 0.2 +0.298 dB (9.24 → 9.54).

`cpps_db` keeps method version 1. The estimator is unchanged: the same frames, the
same parameters and the same mean over frames. The tie choice is the one part Praat
itself leaves to floating-point rounding, and Praat's own browser and Mac builds
already store different values from it at the same version. On recorded voice the
chunked difference is the same size as that build difference, so a new version would
mark as a different method values that differ by less than the installed and browser
values do under one version.

`python -m benchmarks.cpps_parity` is the parity gate for changes to this computation.
It runs the chunked computation on every recording at least one 100 ms window long, at
the production chunk size and a small one, and reports each class separately. Shorter
recordings are listed as skipped, because Praat shortens its window to them and
production analyses them whole. Each recording must match Praat's frame count and
first frame time, and report no stored value exactly when Praat reports none. Its
mean per-frame CPP must be within 0.005 dB of Praat's without window ties and within
0.1 dB with them. Forced onto short corpus files, the tie rule missed Praat by up to
0.096 dB (synthetic 1.2 s vowels) and 0.048 dB (RAVDESS, 3.6 s); Praat's own browser
build missed its Mac build by up to 0.008 dB on the same files. The 0.1 dB bound holds
for voice recordings only. The gate also generates the three tone and constant signals
above on every run and holds them, as a class of their own, to 0.6 dB, so a change
that makes them worse fails.
