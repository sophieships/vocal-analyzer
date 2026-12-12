# Perceived vocal weight · listener study preregistration

This repository record fixes the prospective confirmatory analysis before
recruitment. No listener data have been collected for this protocol. The
[contact and phonation benchmark](../../benchmarks/validation/VOCAL_WEIGHT.md)
is exploratory. Neither an EGG contact difference nor a synthesis setting
defines what a listener hears.

## Question and scope

Can one microphone-only rule identify which of two recordings of the same
speaker sounds heavier or buzzier at matched vowel, pitch and level? The
opposite descriptor is lighter or thinner. The primary endpoint is agreement
with listener majorities for unseen speakers. Only comparisons
within a speaker and capture setup are in scope.

Follow the [Weight & quality boundary](../user/en/quality.md). Acoustics
cannot establish strain or technique safety. Collect optional speaker reports
of effort privately after each take on a separate form with a skip option.
Keep them outside the acoustic and rating datasets. Never use effort to
select pairs, train a model, label a response, explain errors or set a
threshold. Report effort separately as a distribution of self-reports with
its response count. Keep reports hidden from listeners and acoustic analysts.

## Participants and splits

Obtain study approval and informed consent for recording and blinded replay.
Recruit adults who can comfortably produce both requested sounds at one
self-selected pitch. Stop a session on request or discomfort. Do not ask a
speaker to push for pitch or loudness. Recruit across voice types and training
experience. Record the recruitment mix and exclusions by band.

Use the median F0 of a screening vowel to assign one band per speaker.
Enroll 40 speakers below 160 Hz, 40 from 160 to below 220 Hz and 40 at or
above 220 Hz. Within each band, randomly assign 20 to development and 20 to
holdout before recording. Use a seeded permutation of enrollment IDs
(PCG64, seed 11403). All sessions and devices from a speaker stay together.
Exclude speakers who contributed to earlier model development. Treat
speakers as the independent sampling units for the primary analysis.

## Stimuli

1. Record uncompressed mono audio with fixed microphone, distance, gain and
   room. Disable automatic gain control and noise suppression. Record two
   sessions on separate days with the same setup. In each session collect
   /a/, /i/ and /u/ as sustained vowels and in the same short carrier phrase
   with only the target vowel varying. For each task randomize the order of
   the two requested sounds and collect three takes of each. Requests
   describe sound only. They supply no outcome labels.
2. A technician blind to the model and instruction checks clips for clipping,
   interruptions, wrong text and vowel identity. Take the middle 1 s of each
   sustained vowel and the complete phrase with equal silence padding.
   Exclude recordings with clipping, incomplete vowels or unusable pitch tracks
   (under 80% voiced in the target vowel). Measure median F0 on that vowel
   and on voiced phrase frames. Both members must be in the assigned band,
   differ by at most 50 cents on each applicable measure and differ by at
   most 1 dB in original voiced RMS level.
3. Form one pair per speaker, session, material and vowel, one take per
   instruction. Minimize the sum of squared pitch and level differences
   divided by their squared tolerances. Break ties by take order. Never reuse
   a take. Record every unmatched cell. Retain the original capture for
   prediction. Match playback copies by constant gain to −26 dBFS RMS for
   sustained vowels and −23 LUFS integrated for phrases. Verify differences
   ≤0.2 dB or ≤0.2 LU, respectively. Reduce both gains equally if needed
   for 1 dB true-peak headroom. Apply no pitch shift, compression or EQ.

This schedules 12 pairs per speaker and 720 pairs per split. Log missing
cells before prediction. Keep holdout audio and ratings with an independent
custodian until the development rule is frozen.

## Blinding and listener task

Recruit distinct development and holdout panels of adult listeners fluent
in the phrase language. Require headphones and a passed channel check.
Give standardized instructions and practice with unrelated examples. Ask
“Which recording sounds heavier or buzzier, as opposed to lighter or
thinner?” Responses are A, B or no clear difference. Allow one replay.
Hide identity, instructions given to speakers, session, acoustic readings
and all other judgments. Listeners work independently.

Assign 12 distinct listeners per pair, six per presentation order. Randomize
trial order within listener with PCG64 seed 11404. Limit each listener to 60
unique trials, at most one per speaker, plus six hidden order-reversed
repeats from those trials. Exclude incomplete sessions, failed channel checks
and listeners agreeing on fewer than four of six repeats after order
correction. Replace excluded assignments blind to predictions until each pair
has 12 valid votes or the cap of 200 listeners per split is reached.
Repeats measure consistency only. Do not replace speakers or extend
recruitment after inspecting any results.

## Locked analysis

Freeze one candidate for the proposed runtime, its direction, feature extraction,
abstention rules and all coefficients in a versioned manifest before the
custodian releases any holdout results. Fit all normalization and level
adjustment on development speakers only. Freeze a logistic comparator on
signed differences in log F0 and original voiced RMS dB, with no intercept,
using decisive development pairs. Evaluate Practice from its actual live
output and Saved from its saved analysis. Declare the proposed runtime before
unblinding. A subsequent runtime claim requires a fresh holdout.

- A pair is decisive when at least eight of twelve listeners choose the same
  member. Keep all votes in the denominator. Report undecided rates and
  missing predictions by speaker, material, vowel and F0 band.
- For each decisive pair score agreement with the majority as 1, disagreement
  as 0, an exact prediction tie as 0.5 and an abstention as 0. Average within
  each speaker first, then equally across speakers. Use the same pairs for
  the comparator. Report paired differences and participant counts.
- Compute percentile 95% intervals from 10,000 speaker bootstrap draws
  stratified by F0 band (PCG64 seed 11405). Keep each speaker's two sessions,
  vowels and both predictions together. Inference is conditional on this
  listener panel. Report the two materials separately in each band and
  overall. All six cells must pass, with no selection of favorable subsets.
- As a secondary analysis fit a logistic mixed model to individual A/B
  choices, excluding undecided votes. Predict choosing B from the signed
  B minus A score, log F0 and RMS differences, vowel, material, band, and
  score interactions with band and material. Include random intercepts for
  listener, speaker and pair, and a random score slope for listener. Report
  estimates, intervals and convergence failures. This analysis cannot
  override the primary gates.

## Decision before any Practice or Saved axis

These are prospective design thresholds. They have no clinical meaning.
Require **all** of the following in **each** material and band, including
F0 ≥220 Hz.

| Requirement | Minimum |
| --- | --- |
| Matched pairs with complete panels | 100 of 120 from at least 18 holdout speakers |
| Decisive pairs | 75% of rated pairs, with at least 18 speakers contributing |
| Prediction coverage | 90% of all rated pairs |
| Mean within-speaker concordance | 0.70, with 95% lower bound above 0.60 |
| Gain over pitch and level comparator | 0.05, with 95% lower bound above zero |
| Each vowel separately | 20 decisive pairs and concordance ≥0.60 |

Stop with **no go** for any failed gate, undefined interval, incomplete
panel at the recruitment cap, leakage or change to the frozen analysis.
Publish counts and failures even when the study stops. Any revision requires
a new registration and new holdout speakers and listeners. A pass permits
review only for the tested runtime and comparison conditions. It gives no
basis for a universal weight scale, a target band or cross-speaker ranking.
