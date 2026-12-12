# Munson–Dolquist suite

`munson-dolquist` runs the 242 sentence WAVs of Munson and Dolquist (2025, JSLHR,
DOI 10.1044/2025_JSLHR-24-00756; OSF project n3twm, CC-BY-4.0). The 20 speakers, ten of them
trans or nonbinary, gave explicit public-sharing consent. Each speaker's sentences come in five
conditions. The paper (Method, "Acoustic Manipulation of the Stimuli") describes five stimulus
types made with Darwin's (2005) Praat script: original, F0 raised or lowered by 10 %, and
formants raised or lowered by 10 %. The workbook's suffix legend is blank. Grouping its rows by
suffix reproduces the /s/ centroid means of the paper's Table 1 for all five conditions and its
mean aVTL to within 0.1 cm. The F0 means match Table 1 for X, A and B; for Y and Z the workbook
gives 136.7 and 127.9 Hz where Table 1 prints 138.1 and 127.2 Hz. These patterns give this
mapping:

| Suffix | Condition | Label |
| --- | --- | --- |
| X | original | `original` |
| A | F0 lowered 10 % | `f0_lowered` |
| Y | F0 raised 10 % | `f0_raised` |
| Z | formants lowered 10 % | `formants_lowered` |
| B | F0 and formants raised 10 % | `f0_formants_raised` |

B is the paper's "raised formants" type, but it also carries the F0 raise. Table 1's
raised-formants column has the highest mean F0 (142.6 Hz against 130.8 Hz unmodified and
138.1 Hz raised F0). On the same speaker's sentence, B's F0 over Y's is 1.00 in the workbook
(median of 11 pairs) and 0.999 in our pitch median (12 pairs), and B's over Z's is 1.10 in
both (11 pairs), while B's formant dispersion is 1.05 times Y's. The report's perturbation
contrasts therefore compare conditions that differ in one factor: A over X, Y over X and Y over A
(F0), and Z over X and B over Y (formants; F0 is raised in both B and Y).

Three values are committed: the workbook's SHA256, one SHA256 over the OSF listing's
(name, sha256, size) for the 242 WAVs, and one SHA256 over the joined stimulus rows. On first
use the suite fetches the OSF file listing, checks it against the pinned digest, fetches the
workbook (`MunsonDolquist2025_SummaryPerceptionData.xlsx`) and checks its SHA256, checks the
joined stimulus manifest (workbook rows joined to the WAVs by basename) against its pin, and
writes it to `benchmarks/.cache/corpus/munson-dolquist/stimuli-v1.json`. Later loads check the
cached rows against the same pin and read neither the workbook nor the network, so a warm
cache runs after a plain `make sync`. A cached OSF ZIP can restore the workbook by its SHA256
and supply WAVs to batch runs. Single-file requests
can use the pinned URL when the archive lacks the WAV. Both extraction and reuse check
each WAV's size and SHA256. Normalized WAVs are reused when their recorded raw and
normalized SHA256 digests match the current files. Legacy cache entries rebuild once.
Only the first manifest build reads the workbook, which needs openpyxl from the `perception`
extra. The stimulus pin also covers each WAV's OSF URL, so a change of OSF's link format
fails the first build until the pin is updated. 240 rows are rated;
`POV_003_sent16_Y` and `POV_009_sent12_Z` have no workbook row and stay out of every perception
join. Empty workbook cells stay null. The manifest keeps the listeners' gender categorization
shares (three listener groups) and leaves out the orientation columns.

```bash
uv run --extra perception python -m benchmarks.run --suite munson-dolquist --subset all
uv run --extra perception python -m benchmarks.validation.munson_dolquist_report <run_dir>   # writes munson-dolquist-report.{json,md}
```

The suite rows are continuity coverage for gender-diverse connected speech. The offline report
holds everything that compares against the workbook or the listeners:

- comparator: our pitch, apparent tract length, H1-H2 and /s/ moments against the workbook's `f0`, `sentVTL`,
  `H1-H2`, `m1` and `m2`, computed by another lab with Praat-based tools on the same files.
  The workbook's F0 is a vowel-midpoint average and its aVTL comes from a separate acoustic
  method. These are cross-method comparisons, like the openSMILE export;
- perturbation: per-token ratios between two conditions of one speaker's sentence that differ
  in F0 alone or in the formants alone, for pitch, formant dispersion, F1–F3 and apparent tract length;
- /s/ band: sibilant moments at 16 kHz using 1–8 kHz, compared with moments at 44.1 kHz
  using 1–11 kHz, 1 kHz to Nyquist, and 0 Hz to Nyquist. These comparisons reuse the
  accepted frames and change both the sample rate and the frequency window;
- listener association: Spearman rank correlation of our readings and the workbook's with
  each listener group's share, with 95 % intervals from a bootstrap over speakers.

No workbook value or listener share enters a metric, tolerance or baseline, and the suite
makes no perceived-gender claim.

## Formant perturbation result

The two formant contrasts below are median ratios over pairs of one speaker's sentence
(12 pairs from 12 speakers each; the workbook's aVTL has 11 pairs for B over Y), from one
Linux x86-64 run of the suite and the offline report. The F0 contrasts A over X (13 pairs)
and Y over A (12 pairs) move our pitch median by 0.8995 and 1.2215 against nominal 0.9 and
1.2222, and leave our formant readings within 0.8 %.

**Run** — `benchmarks.run` and `benchmarks.validation.munson_dolquist_report` (Munson–Dolquist) on 2026-11-20 at recorded revision `2b7e9548` with uncommitted changes.

| Contrast | Nominal ratio | Formant dispersion | F1 | F2 | F3 | Apparent tract length | Workbook aVTL |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Formants lowered (Z over X) | 0.9 | 0.9526 | 0.9186 | 0.9258 | 0.9363 | 1.05 | 1.0356 |
| Formants raised, F0 raised in both (B over Y) | 1.1 | 1.0514 | 1.1266 | 1.0911 | 1.0748 | 0.9513 | 0.9084 |

Formant dispersion moves in the direction of the shift but by about half of it: 4.7 % and
5.1 % for nominal 10 % shifts. F1 to F3 each move 6.4 % to 12.7 %, and the workbook's aVTL,
computed by another lab, moves 3.6 % and 9.2 %. Formant dispersion is a least-squares slope
over the F1–F4 medians; with all four present it equals 0.3 × (F4 − F1) + 0.1 × (F3 − F2),
so a proportional shift of F1 to F3 moves it by the same proportion only if F4 shifts by that
proportion too. The report does not list F4, and why dispersion moves less than F1 to F3 is
not yet established.

The registry baseline is `munson-dolquist-v1-16khz`, blessed on the Mac. It gates each row's
whole-recording readings against the blessed values; no CI job runs the suite.
