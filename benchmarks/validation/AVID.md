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
Each selected cut needs one matching label. A duplicate and a missing sentence
label affect a speaker outside this sample.

To recover the same cut in the stereo originals, the suite finds the published
waveform by normalized cross-correlation at 2 kHz and refines the match at the
published clip's rate. Some released cuts match only part of the original at the
recovered offset. The suite verifies sample times with a local correlation of at
least 0.90 over 50 ms and masks frames outside this verified region. A sentence
needs 0.15 s of verified waveform to enter the pitch comparison.

The first three normal sentences in each session identify the microphone channel
and resolve competing originals for the same speaker. The winning original and
channel must provide at least 0.15 s of verified waveform and lead the runner-up by
0.05 s. The audit records evidence for both candidates and any excluded sentences.

For each session the suite measures the EGG-to-microphone lag using the speech LPC
residual at dEGG closures over 0–3 ms, as in the ARCTIC EGG derivation. It uses the
median lag to query the shared dEGG/Praat EGG reference on the analyzer's 10 ms
frame centers. Positive lag means the acoustic signal follows EGG. Ambiguous EGG
frames are masked. The output includes the per-session channel, delay distribution,
search boundary count and alignment coverage.

## Results

`summary.md` pools sentence pitch by corpus sex label and effort, with additional
loud and very-loud cells for women whose voiced EGG mean reaches 250 Hz. For paragraph
rows, it reports mean paired differences from normal effort for whole-recording
formant dispersion, CPPS and corrected H1\*–H2\*, with speaker-bootstrap 95% intervals.
`rows.json` and `sessions.json` hold the local measurements and audit. The paragraph
contrasts describe metric sensitivity to effort under this protocol. AVID supplies an
instrumental pitch reference and effort labels. The suite has no pass thresholds.
