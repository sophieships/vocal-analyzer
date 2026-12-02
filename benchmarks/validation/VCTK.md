# vctk-continuity suite

Run `make bench BENCH_ARGS="--suite vctk-continuity --corridor on"`, then
`make bench-vctk-report VCTK_REPORT_ARGS="<run-dir> --rows <output.json>"`.
The report refuses a run without corridor search or of another cohort.

[CSTR VCTK 0.92](https://doi.org/10.7488/ds/2645) is licensed under
[CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/). The ZIP is read by byte range
into the local corpus cache; audio and row-level outputs stay local.

## Rows

The suite selects 40 female-labeled and 20 male-labeled VCTK 0.92 speakers.
A speaker needs mic1 audio and transcripts for all 19 Rainbow clips (006–024)
and at least ten newspaper sentences. A speaker is excluded when a Rainbow
transcript has words before or after the sentence most transcripts share
(p270, p282 and p284 carry a joined newspaper line). Of 63 women, 42 are
eligible; the 19-clip rule removes 21, including English 18 to 9 and Scottish 5
to 1. Of 47 men, 35 are eligible: one lacks ten sentences, the 19-clip rule
removes 9 and joined text 2. Each eligible sex-by-accent cell gets one seat; the
rest go to the largest cell size divided by its seats plus one, ties in accent
order. A versioned hash of the speaker ID orders speakers within a cell. Each
speaker gives one joined Rainbow row and the first ten newspaper sentences.
Preprocessing converts the 48 kHz source to 16 kHz. Published notes document
low-frequency noise on mic1.

## Scope

The suite is descriptive and gates nothing. VCTK has no independent acoustic
reference values, the suite has no pass thresholds and no blessed baseline, and
`benchmarks.compare` applies no metric tolerances to it. The report gives missing-output
and warning rates by accent and sex label, warnings by reason, missing display fields,
whole-recording formant ceilings, and formant dispersion and apparent tract length
quantiles. Cells under five speakers are labeled descriptive only.
