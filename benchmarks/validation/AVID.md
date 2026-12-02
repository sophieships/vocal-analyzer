# AVID effort suite

Run `make bench-avid AVID_ARGS="--out <report-directory>"` after `make sync`.
With no arguments, the report goes under the benchmark artifacts directory in `avid/`.
The command downloads the 9,947,986,886-byte `AVID.zip` from Zenodo record 10524873
and checks its SHA-256, `29ba169c288414ebd8a775cb25610aaa0023c11a71c25adf87ffa6985120da9c`.
The archive used to establish that pin matched Zenodo's published MD5,
`f103fe9592dc78a58915e72b84c08f79`.
The ZIP stays in the benchmark download cache at
`benchmarks/.cache/downloads/avid_v4.zip` in a checkout.
Selected WAV members are decoded in memory. The separate full-band ZIP is optional
to the source release and the suite uses only `AVID.zip`.

The [Aalto Vocal Intensity Database v4](https://doi.org/10.5281/zenodo.10524873) is
licensed under [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/). Cite the
[companion paper](https://doi.org/10.1016/j.specom.2024.103039) with the dataset.
The lane runs on demand. Audio, published label tables and row-level outputs stay local.

## Rows and reference

The two Repository 2 CSVs supply sex, speaker and effort labels. Within each sex label,
the suite orders speakers by SHA-256 of `avid-v4:<speaker-id>` and takes the first ten.
It uses sentences 1–5 in each of the two sessions and paragraph 1 in session 1, at all
four efforts, for 800 sentences and 80 paragraphs. Paragraph 1 has common text across
speakers and efforts. The suite uses the published mono cuts as analyzer input.
Each selected cut needs exactly one label row, and the run stops otherwise. In the
published tables, speaker 35, who is outside this sample, has two labels for
session-2 sentence 4 loud (`sp35_s2_sen4_loud.wav` and `sp35_s2_sen4_loud 2.wav`)
and none for session-1 sentence 4 loud.

To recover the same cut in the stereo originals, the suite finds the published
waveform by normalized cross-correlation at 2 kHz and refines the match at the
published clip's rate. If the whole-cut offset verifies less than 0.15 s, the suite
tries 200 ms blocks at 100 ms intervals and keeps the offset with the most verified
samples. The suite verifies sample times with a local correlation of at
least 0.90 over 50 ms and masks frames outside this verified region. A sentence
needs 0.15 s of verified waveform to enter the pitch comparison. No two accepted
cuts may share samples of one original recording; if two do, the run stops with an
error that names both.

The first three normal sentences in each session identify the microphone channel
and resolve competing originals for the same speaker. A candidate needs at least two
verified anchors per session. The midpoint between the ordered median anchor starts
defines a split on both sample grids. Whole-cut and short-block searches then stay
inside the cut's session interval. The winning channel must provide at least 0.15 s
of in-session verified anchors and lead the runner-up by 0.05 s. The audit records
the search intervals in original samples and any excluded sentences.

For each session the suite measures the EGG-to-microphone lag using the speech LPC
residual at dEGG closures over 0–3 ms, as in the ARCTIC EGG derivation. It uses the
median lag to query the shared dEGG/Praat EGG reference on the analyzer's 10 ms
frame centers. Reference extraction uses up to 200 ms of original EGG on each
side of the cut. Positive lag means the acoustic signal follows EGG. Ambiguous EGG
frames are masked. The output includes the per-session channel, delay distribution,
search boundary count and alignment coverage.

## Results

`summary.md` pools sentence pitch by corpus sex label and effort. It also follows
the same women across all four efforts, selecting them by a mean voiced EGG F0
above 250 Hz in loud speech. For paragraph
rows, it reports mean paired differences from normal effort for whole-recording
formant dispersion, CPPS and corrected H1\*–H2\*, with speaker-bootstrap 95% intervals.
`rows.json` and `sessions.json` hold the local measurements and audit. The paragraph
contrasts describe metric sensitivity to effort under this protocol. AVID supplies an
instrumental pitch reference and effort labels. The suite has no pass thresholds.

### Cached validation result

One run of the 20 speakers from the verified local ZIP on November 20, 2026 retained
796 of 800 sentences and all 80 paragraphs. The four excluded sentences are speaker
31's session-1 sentence 1 at all four efforts: each verified 0.05 to 0.10 s of
waveform, under the 0.15 s minimum. The run scored 46,779 of 92,346 candidate
sentence frames (50.66%) after waveform and EGG agreement checks.

**Run** — `make bench-avid` (AVID sentences) on 2026-11-20 (run commit unknown). Numbers last changed in `5fb2bd15` on 2026-11-20.

| Group | Speakers (n) | Sentences (n) | Frames (n) | Scored frames (n) | Mutually voiced frames (n) | Octave errors (%) | Fine MAE (Hz) | V/UV agreement (%) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| female soft | 10 | 99 | 12525 | 5260 | 3377 | 2.55 | 2.24 | 89.39 |
| female normal | 10 | 99 | 11450 | 5193 | 4038 | 0.77 | 2.19 | 93.43 |
| female loud | 10 | 99 | 11944 | 5647 | 4855 | 0.16 | 2.33 | 95.57 |
| female very loud | 10 | 99 | 11904 | 5339 | 4699 | 0.32 | 2.38 | 95.02 |
| male soft | 10 | 100 | 11129 | 7054 | 4614 | 0.91 | 1.22 | 93.92 |
| male normal | 10 | 100 | 10585 | 6273 | 5084 | 0.16 | 1.27 | 97.48 |
| male loud | 10 | 100 | 11181 | 6061 | 5243 | 0.42 | 1.48 | 97.56 |
| male very loud | 10 | 100 | 11628 | 5952 | 5180 | 0.19 | 1.60 | 95.78 |
| female soft, loud EGG mean >250 Hz | 4 | 40 | 4685 | 1991 | 1117 | 0.98 | 2.55 | 85.23 |
| female normal, loud EGG mean >250 Hz | 4 | 40 | 4359 | 1998 | 1449 | 0.62 | 2.84 | 90.99 |
| female loud, loud EGG mean >250 Hz | 4 | 40 | 4712 | 2239 | 1840 | 0.05 | 3.07 | 94.10 |
| female very loud, loud EGG mean >250 Hz | 4 | 40 | 4629 | 1913 | 1634 | 0.06 | 3.05 | 94.15 |

Octave error uses mutually voiced frames. Fine MAE excludes gross errors above 20% relative F0 error. V/UV agreement uses verified, finite EGG reference frames. The >250 Hz rows follow women whose mean voiced EGG F0 in loud speech exceeds 250 Hz.

Paired paragraph differences from normal effort in the same run:

**Run** — `make bench-avid` (AVID paragraphs) on 2026-11-20 (run commit unknown). Numbers last changed in `aec2d7dd` on 2026-11-20.

| Group | Effort minus normal | Metric | Speaker pairs (n) | Mean delta | 95% interval |
| --- | --- | --- | ---: | ---: | ---: |
| all | soft | Dispersion (Hz) | 20 | +35.46 | +2.58 to +79.44 |
| all | soft | CPPS (dB) | 20 | -1.40 | -1.78 to -1.04 |
| all | soft | H1\*-H2\* (dB) | 20 | +3.25 | +1.66 to +4.87 |
| all | loud | Dispersion (Hz) | 20 | -16.20 | -45.29 to +17.39 |
| all | loud | CPPS (dB) | 20 | +0.69 | +0.39 to +1.06 |
| all | loud | H1\*-H2\* (dB) | 20 | -1.21 | -1.98 to -0.38 |
| all | very loud | Dispersion (Hz) | 20 | -34.20 | -67.87 to +7.12 |
| all | very loud | CPPS (dB) | 20 | +0.65 | +0.32 to +0.99 |
| all | very loud | H1\*-H2\* (dB) | 20 | -1.97 | -3.30 to -0.73 |
| female | soft | Dispersion (Hz) | 10 | +62.40 | +5.01 to +141.18 |
| female | soft | CPPS (dB) | 10 | -1.43 | -1.88 to -0.98 |
| female | soft | H1\*-H2\* (dB) | 10 | +3.09 | +0.63 to +5.18 |
| female | loud | Dispersion (Hz) | 10 | -2.25 | -39.47 to +52.77 |
| female | loud | CPPS (dB) | 10 | +0.53 | +0.25 to +0.79 |
| female | loud | H1\*-H2\* (dB) | 10 | -2.20 | -3.28 to -1.14 |
| female | very loud | Dispersion (Hz) | 10 | -21.26 | -78.54 to +50.64 |
| female | very loud | CPPS (dB) | 10 | +0.51 | +0.10 to +0.96 |
| female | very loud | H1\*-H2\* (dB) | 10 | -3.66 | -5.45 to -2.04 |
| male | soft | Dispersion (Hz) | 10 | +8.52 | -14.92 to +29.57 |
| male | soft | CPPS (dB) | 10 | -1.37 | -1.94 to -0.81 |
| male | soft | H1\*-H2\* (dB) | 10 | +3.41 | +1.21 to +5.62 |
| male | loud | Dispersion (Hz) | 10 | -30.15 | -65.75 to +8.66 |
| male | loud | CPPS (dB) | 10 | +0.84 | +0.30 to +1.49 |
| male | loud | H1\*-H2\* (dB) | 10 | -0.22 | -1.18 to +0.71 |
| male | very loud | Dispersion (Hz) | 10 | -47.13 | -79.54 to -13.45 |
| male | very loud | CPPS (dB) | 10 | +0.78 | +0.27 to +1.28 |
| male | very loud | H1\*-H2\* (dB) | 10 | -0.28 | -1.51 to +0.84 |

Each speaker contributes one paired difference per metric and effort. Intervals use 2,000 speaker-level bootstrap resamples with seed 1366.
