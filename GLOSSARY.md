# Vocal Analyzer glossary

Standard domain, acoustic, and application vocabulary for Vocal Analyzer. Use one term per concept across code, UI text, and documentation. Avoid the synonyms listed after _Avoid_.

## Acoustic and validation terms

**Fundamental frequency (F0)**:
The repetition rate of vocal-fold vibration during voiced speech, measured in Hz. Reported in headlines as the voiced-frame median (`f0`).
_Avoid_: base frequency, tone

**Pitch expressiveness**:
Pitch variability across voiced speech, measured as the standard deviation of voiced F0 in semitones relative to the recording's median F0 (`pitch_expressiveness`).

**Pitch range**:
The span between the 5th and 95th percentiles of voiced F0 in Hz (`pitch_range`, method version 3). `pitch.min` and `pitch.max` record the lowest and highest voiced frames.

**Formants (F1–F4)**:
Resonant frequencies of the vocal tract, ordered from lowest to highest frequency in Hz. Extracted by Rust Burg LPC.

**Formant dispersion (D4)**:
The spacing between adjacent formants, in Hz (`formant_dispersion`): the least-squares slope of formant frequency against formant number. It is fitted to the whole-recording medians of F1–F4 and needs at least three of them. Canonical default metric for resonance across headlines, history, benchmarks, and Compare.

**Apparent tract length (VTL)**:
The resonance display in centimeters derived from formant spacing via an idealized uniform-tube model (`35000 / (2 × D4)` cm, `vtl_cm`). A display unit for resonance, never a 0–100 score. Bands shown in centimeters apply the same conversion.

**Resonance (F1–F3)**:
Mean spacing across the first three formants, `(F3 − F1) / 2` in Hz (`resonance_f1_f3`), displayed on the live gauge, timeline, Compare lane, and saved-take card. Follows the resonance unit setting and is never shown with a band or score.

**Whole-recording formants**:
Medians of F1–F4 across all voiced frames of a recording, and the D4 computed from those medians. The continuity baseline for history, benchmarks, and comparisons.

**Per-vowel formants**:
Formant medians grouped by detected or aligned vowel nuclei and weighted by track stability. Additive to whole-recording formants and never a replacement for them.

**Formant-ceiling corridor**:
The search range of Burg maximum-formant ceilings evaluated to select the most stable formant tracks for a recording (`--corridor on` in benchmarks; enabled by default in the app).

**CPPS (smoothed cepstral peak prominence)**:
Prominence of the fundamental cepstral peak above a regression trend line, in dB (`cpps_db`), using the Rust cepstral estimator. Higher values indicate stronger periodicity and clearer voicing.

**HNR (harmonics-to-noise ratio)**:
Ratio of periodic harmonic energy to aperiodic noise energy in voiced speech, in dB (`hnr_db`).

**H1\*−H2\* and H1\*−A3\***:
Amplitude differences between the first harmonic and either the second harmonic (`H1*−H2*`) or the third-formant peak (`H1*−A3*`), corrected for vocal-tract formant boost (Iseli et al. 2007), in dB. Acoustic correlates of glottal open quotient and spectral slope.

**Spectral tilt / LTAS**:
Slope and band-energy balance of the long-term average spectrum (alpha ratio, Hammarberg index, spectral slope). Descriptive timbre cues sensitive to recording microphone and room acoustics.

**Capture conditions**:
The recording setup and channel characteristics that can influence a reading. Effective bandwidth estimates the upper limit of the recorded speech spectrum. Level stability describes the spread of voiced frame levels in dB.

**Sibilant spectral moments**:
First four moments of the voiceless sibilant spectrum (/s/, /ʃ/): center of gravity (`sibilant_cog`, Hz), spread, skewness, and kurtosis.

**Jitter and shimmer**:
Cycle-to-cycle perturbation of fundamental period (local jitter, %) and glottal pulse amplitude (local shimmer, %).

**Evidence tier**:
Classification of a metric's validation support in `summaries/evidence_tiers.py` (`externally anchored`, `externally validated perception`, `continuity-tested`, `descriptive only`, or `experimental`). Distinct from per-recording `metric_evidence` confidence.

**MDC95 (minimal detectable change, 95%)**:
The difference `1.96 × √2 × SEM` that two measurements of an unchanged voice exceed about 5% of the time under independent, normally distributed errors. The [repeatability study](benchmarks/NO_CHANGE.md#pitch-and-dispersion-decisions) checks that assumption against observed pairs.

## Practice and application terms

**Your band**:
The learner's effective pitch or resonance range derived from the active profile and band overrides (for example, 165–255 Hz).
_Avoid_: goal band, target band, pitch target, target, reference profile

**Profile**:
The setting that selects reference bands: one of the three reference profiles (`Feminine reference`, `Masculine reference`, `Androgynous reference`) or `Tracking only` (no bands).
_Avoid_: base profile, Tracking only (no target)

**Exercise target**:
The instantaneous value a drill scores against (for example, 180 Hz) or a time-varying target contour.
_Avoid_: goal

**Tolerance**:
The accepted deviation from an exercise target, stored in cents (`tolerance_unit`, for example ±95 cents).
_Avoid_: near margin

**Exercise window**:
The accepted scoring range around an exercise target: `target ± tolerance` (for example, ~170–190 Hz). Practice shows it as `"the target"`.
_Avoid_: band

**Near margin**:
The display-only buffer outside a band edge (`1 ST` for pitch, `0.5 ST` for resonance, floored at `2×` repeatability tolerance).
_Avoid_: tolerance

**Anchor**:
The reference pitch from which an exercise target is derived, tagged with its source: `default` (180 Hz), `recording-derived` (history median), `saved` (practice override), or `assessment`.
_Avoid_: recent median

**Live snapshot reference**:
A pinned resonance value captured from the live estimator along with its vowel, chain step, and pitch context; neutral and unscored.
_Avoid_: goal, target

**Supplied text**:
The sentence, line, passage, or chain step shown to the learner, keyed by a content ID from its corpus (practice corpus or assessment stimulus).
_Avoid_: prompt, phrase (except `phrase_text`, retained for serialization compatibility)

**Segment**:
One unit of supplied text with its own feedback visibility and advance rule.
_Avoid_: step, line, stage, sentence (in code)

**Sequence**:
An ordered list of segments with explicit start and end rules.
_Avoid_: set, chain, passage, level (in code)

**Feedback exposure**:
Record of which feedback visibility mode (`Guide`, `Glance`, or `Blind`) the learner saw across each capture-clock interval.
_Avoid_: mode (when recorded)

**Take context**:
All parameters frozen at Start that define what a take's score means.
_Avoid_: metadata

**Score method**:
The scoring specification for a take: `score_version`, `error_unit`, tolerance and unit, contour version, and F20 separation policy.
_Avoid_: scoring

**Median offset**:
Signed median offset of a cents-scored take from its exercise target (for example, −40 cents below target), saved as `median_offset`.
_Avoid_: error, accuracy

**Offset spread**:
Interquartile range of a take's offsets from its exercise target, displayed as `"Middle half of offsets spans N cents"` and saved as `offset_iqr`.
_Avoid_: variance, consistency

**Adaptive target**:
A saved pitch anchor that Constant pitch and Chant step 50 cents toward the learner's band after a qualifying saved take, or 50 cents back after a stable miss away from the band, clamped to 60–700 Hz.
_Avoid_: auto target, difficulty

**Proposal**:
An offered update to the next take's anchor shown on the recap (for example, `"target steps up to 185.3 Hz when you save"`). Written only on Save; canceled by `"Keep today's target"`, Discard, a band edit, or `"Use my recordings"`.
_Avoid_: suggestion, step (for an unsaved value)

**Starting target**:
The saved anchor offered from a first usable Constant pitch or Chant take's median while the active anchor is the 180 Hz default (for example, `"Use 120 Hz as my starting target"`). Shown after the rating or Skip, saved immediately on accept, and recorded as the initial anchor for subsequent steps.
_Avoid_: first-use anchor, measured anchor

**Step context**:
Metadata stored alongside a stepped anchor in `target_overrides.pitch.step_context`: initial anchor, goal fingerprint, goal edges, and step direction. Retreats stop at the initial anchor.
_Avoid_: history

**Session**:
Practice's guided plan for a day, composed of stages (`warmup`, `drill`, `carryover`), such as `"Higher pitch"`.
_Avoid_: ladder, plan (in copy)

**Stage**:
One exercise and suggested duration within a guided session.
_Avoid_: rung, step

**Take**:
Audio captured in Practice, before or after saving.
_Avoid_: recording (for something that could be an uploaded file)

**Recording**:
Any entry listed in Recordings: an added audio file or a saved Practice take.
_Avoid_: take, session, entry (in copy)

**Reference recording**:
A saved recording chosen for a goal. Compare pairs it with the open reading and keeps the recordings in date order.

**Reading**:
The analyzed metric view displayed on Recordings for a single recording.
_Avoid_: report

**Recordings**:
The application page that lists saved recordings and opens individual readings or comparisons.
_Avoid_: Studio (in copy)

**The analyzer**:
The downloadable browser analysis runtime package and the Settings section that manages it.
_Avoid_: analysis runtime, analysis engine, acoustic runtime, package (in copy)

**Persistent storage**:
Browser storage protected from automatic eviction when disk space is low.
_Avoid_: protected from clean-up

**Edited transcript**:
User-corrected words stored beside Whisper's transcript, with each word timed against Whisper's output and flagged where changed; re-analysis can use it in place of Whisper's words.
_Avoid_: corrected transcript, custom words

## Interface copy

Canonical UI strings shared across the app, user guide, and tour: `"Your band"`, `"This exercise's target"`, `"Saved practice anchor"`, `"Default anchor (180 Hz)"`, `"Live snapshot reference"`, `"Middle half of offsets spans N cents"`.

## Comparison identity

Comparison identity depends on effective bands and target directions, independent of display units, theme, and chant level. Its fingerprint rounds Hz values half away from zero to one decimal place. Definition digests serialize sorted JSON keys with uniform numeric precision (including integer-valued floats) and no whitespace.
