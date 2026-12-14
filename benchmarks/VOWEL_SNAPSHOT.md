# Personal vowel shift in Practice

**Decision.** Keep the signed percentage from the learner's locked vowel
baseline. Pitch alone changed the final reading by at least 0.5 percentage
points on 8 of 18 synthetic pairs with identical tract geometry. One pair
went from one side of the baseline to the other. A sign cannot establish
whether the sound became brighter or darker.

This check concerns [Your mark](../docs/design/redesign/PRACTICE-RESONANCE.md#personal-vowel-envelope-snapshot-your-mark).
The connected-speech [resonance scale](RESONANCE_SCALE.md) has a different
reference. The live F1–F3 gauge measures spacing. Neither enters this check.

## Protocol

**Run** — December 14, 2026 at `6c9bb88d5`. Use the pinned 883,006-byte
`vocal_core_wasm.wasm`, SHA-256
`152a4a32c7c3588edc38b30d1d01b922e8363cf803130bbd1bcca8e076f70cf3`.
Practice already showed neutral numbers. We evaluated the former 0.5-point
direction rule offline. No experimental A/B estimator supplied feedback.

Before replay we required at least 80% coverage on both rendered and final
readings, at most 5% false directions on unchanged controls, at most 5% sign
reversals, at least 90% correct signs among answers on known changes, and no
contradictions on reversing playback. A population claim also requires an
independent speaker sample with a 95% upper bound of at most 5% false directions.
These development examples cannot establish that bound.

Feed mono float32 PCM at 48 kHz in complete 960-sample blocks. Use
`attachVowelSnapshot` with a MessageChannel in place of worker scheduling.
Drive the registered Practice snapshot module in jsdom. Start calibration,
feed the glide, lock, then play A, B, B, A as separate takes under that same
lock. Wait for each reply and call `onRenderLive` before reading the live text.
Append 200 ms silence to each hold. Stop between takes and clear between
pairs. This tests ordered replies and rendering, without measuring wall-clock
latency. Compare the two orders once per pair.

Use Praat autocorrelation (Parselmouth 0.4.7, 65–650 Hz, 5 ms step) at the
centers of the worker's trailing 50 ms windows, every 20 ms. Require 15 voiced
hops in each hold. Score reference-voiced centers from 300 ms after onset.
For each hold use the median of available values at each of three stages.

1. **Raw** uses numeric worker matches before confidence filtering.
2. **Fresh** accepts moderate and high confidence matches only.
3. **Rendered** uses the signed, one-decimal number in the panel. Practice takes
   a rolling median of up to five recent matches. A weak or unvoiced match
   clears this history.

**Final** uses only the displayed value at the last reference-voiced hop.
Never carry an earlier answer forward. A missing side means no pair decision.
A directional difference means B minus A is at least +0.5 or at most −0.5
percentage points. That subtraction measures sensitivity in this study.
The panel itself compares a hold with its glide.

## Synthetic controls

Use `benchmarks.contrast_controls.control_pairs((140, 220, 320))`, spanning
ah, ee and oo and lengths 15.5 and 17 cm. Calibrate on the 1.2 s glide
from 130 to 175 Hz. The change shortens the front third by 20%, raising the
first three resonances by different amounts. Pair each change with its
unchanged control using the same timing and excitation. The breathier source
uses Rd 1.45 and −22.5 dB aspiration. For the other controls, repeat the
first hold exactly, replace it with silence, or render it again with the same
seed and onset, changing only pitch by +2 semitones or aspiration to −15 dB.

Each row has 18 paired attempts. These reuse the same 18 initial holds. Counts are directional differences. For a
shortened tract the expected direction is positive. For unchanged geometry
either direction is a false cue. A reversal means a hold reached both signed
boundaries at different hops. Count once per pair if either side reversed.

| B relative to A | Raw | Fresh | Rendered | Final | Reversals raw / fresh / rendered |
|---|---:|---:|---:|---:|---|
| Identical audio | 0 | 0 | 0 | 0 | 1 / 1 / 0 |
| Independent timing and source seed | 0 | 0 | 0 | 0 | 1 / 1 / 0 |
| Aspiration alone | 0 | 0 | 0 | 1 | 9 / 9 / 0 |
| Breathier source and independent timing | 7 | 7 | 7 | 7 | 8 / 8 / 0 |
| Pitch alone | 6 | 6 | 7 | 8 | 1 / 1 / 0 |
| Shortened front | 18 | 18 | 18 | 18 | 1 / 1 / 0 |
| Shortened front and breathier source | 17 | 17 | 17 | 17 | 1 / 1 / 0 |
| Silence | 0 | 0 | 0 | 0 | 1 / 1 / 0 |

Silence withheld all 18 comparisons at every stage. Its reversal was in A.
Every other pair had both readings at every stage. The 36 simulated geometry
changes gave 35 correct, zero wrong and one subthreshold result at each
stage. The miss was high oo. No final synthetic reading opposed an earlier
rendered direction within its hold.

The 90 voiced unchanged pairs gave 13, 13, 14 and 16 false directions
respectively. Final counts were 5/30 at 140 Hz, 3/30 at 220 Hz and 8/30
at 320 Hz. Even without differencing holds, the former rule applied to the
unrounded rolling estimate would label B relative to the glide in 26/90
final readings, including 5/18 identical copies. Rounding first gives 30/90.
It labeled all 36 shortened B holds positive. Smoothing reduced reversals
but did not remove the confounds.

## Separate performances and resynthesis

Use the development speakers from the [Saarbrücken Voice Database](https://doi.org/10.5281/zenodo.16874898)
(Pützer and Barry, Saarland University, CC BY 4.0). Keep each person's
sessions, edits, vowels and playback orders together. Use only the speech
members of `data.zip`. Read CSL at 50 kHz and use `avid.resample` to 48 kHz.
Use the corresponding low-high-low glide from the first eligible session.

For reproduction, use `svd.select_sessions` on the overview and ZIP index
with the per-cell limit set to the overview length. Exclude speakers in
`svd.read_sessions()`. Interpret the first eight bytes of SHA-256 of
`vocal-analyzer-group-v1/svd/{SprecherID}` as a big-endian integer. Keep
remainders below 70 modulo 100. Use only the two selections below. Verify
the member lists against the frozen development selection before reading
audio. For each selection strip the leading `data/` from ZIP names, sort
`name<TAB>crc32 in eight lowercase hex digits<TAB>size` rows, join with
newlines without a trailing newline and hash the UTF-8 bytes with SHA-256.

- **Separate days.** Use every pair of normal-labeled sessions per repeat
  speaker in numeric session order, for a, i and u at low, normal and high
  pitch. The 63 held members have digest
  `8f046ce64e90febe80b6ad9c6b48ef52af2ed7d0cec751d2c2bd9000eb2e77d7`.
  The nine calibration members have digest
  `0b0a357a721fc6e0d45e2fca447656c67e695e73ffe6efaef4724f6462cc2766`.
- **Edited holds.** Exclude those repeat speakers. Sort by SHA-256 of
  `svd-dev-pilot/{session}` and take the first 24 speakers. The 144 high
  holds and glides have digest
  `4a47820b1f99a45ac96a18803b752c16c3d8eebb8f1ba6941de852ab91134be6`.
  In Praat use To Manipulation (10 ms, 65–650 Hz), multiply the pitch tier
  by 1 or 2^(2/12), replace the tier and resynthesize by overlap-add. Reset
  the random seed to 1,000 times the session number plus the vowel character
  code for each edit. Scale the three waveforms together to peak 0.8.

Counts below describe differences, **not errors**. The two performances can
differ in articulation. Resynthesis can also move the measured envelope.
The matched row is a subset of the first. The four edit rows reuse the same 72 sources. Reversals at final count pairs
where a final direction opposed an earlier rendered direction in that hold.

| A and B | Pairs | Raw / fresh / rendered / final directions | Reversals raw / fresh / rendered / final | Missing at each stage |
|---|---:|---|---|---:|
| Separate performances | 45 | 41 / 41 / 41 / 44 | 31 / 31 / 22 / 21 | 0 |
| Within one semitone | 11 | 11 / 11 / 10 / 11 | 7 / 7 / 5 / 5 | 0 |
| Identical copy | 72 | 0 / 0 / 0 / 0 | 41 / 41 / 29 / 27 | 1 |
| Original and neutral resynthesis | 72 | 6 / 6 / 7 / 10 | 42 / 42 / 30 / 28 | 1 |
| Original and raised pitch | 72 | 65 / 65 / 64 / 67 | 51 / 51 / 38 / 36 | 1 |
| Neutral and raised resynthesis | 72 | 63 / 63 / 67 / 67 | 52 / 52 / 38 / 35 | 1 |

Three speakers provided seven sessions. Only 11 pairs had Praat median
pitches within 100 cents, four ah, three ee and four oo. They came from
two speakers, nine from one person. Restricting to each person's first
two sessions left two matches. One recording appeared under two ee pitch
labels. Excluding affected pairs left ten matches, nine directional at
the rendered stage and ten at final.

One glide lacked enough voiced frames, accounting for all four missing
edited comparisons. Across the 24 speakers, neutral resynthesis alone gave
final differences for ten people. Comparing neutral and raised resyntheses
gave final differences for all 24. In the copy condition both holds had the
same result, yet 65 of the 71 supported holds reached the former direction
boundary relative to the glide before rounding.

## Timing, pitch and confidence checks

Across 473 successfully calibrated pairs, reversing the order reproduced
every raw shift, confidence grade, reason and displayed number for the corresponding
hold. All 1,892 take starts had two empty hops. No displayed number remained
after 60 ms of trailing silence. There were no outstanding core allocations
after clearing the baselines.

No low-confidence number occurred in the main trials. For a separate check,
calibrate on a one-second 140 Hz sawtooth, then feed one second each at 140,
270, 140 and 270 Hz. Restart phase at zero each second and advance it before
each sample, using half the centered fractional phase as amplitude. All 40
low-confidence replies showed the recalibration message. Twenty directly
followed a number. The first supported reading starts a new median.

Check the live pitch stream against Praat at each emitted frame timestamp,
with silence to drain the delayed tail. Count each distinct input once per
group. All 5,481 reference-voiced synthetic hops had a live estimate within
100 cents. For the 62 distinct separate-session holds, 136 of 4,486 paired
hops differed by over 100 cents. The live median check accepted one more
pair than Praat. For the 216 original and resynthesized inputs, 269 of
12,380 paired hops differed by over 100 cents and four reference-voiced hops
had no live estimate. The two resyntheses differed by 150–250 cents in
median pitch in all 72 trials.

Run `make web-test` for the five-frame window, gap handling and confidence
checks. Run `make web-e2e E2E_ARGS="--project=chromium --project=firefox practice-vowel-calibration.spec.mjs"`
for lock, stop, fresh audio and clear in the browser and installed apps.

The [same-note comparison](PAIRED_VOWELS.md) uses the same development
performances to check a separate research method that compares two holds
directly.
