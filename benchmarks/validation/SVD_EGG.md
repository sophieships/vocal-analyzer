# svd-egg suite

`svd-egg` scores pitch tracking against the electroglottograph (EGG) channel of the
Saarbrücken Voice Database (Zenodo 16874898, CC-BY-4.0). It is exploratory: no baseline is
blessed and the rows carry no `expected_values`.

## Rows

Manifest `svd-egg-v2` holds 919 rows from 233 normal-labeled sessions: /a/, /i/ and /u/ at high
pitch (`*_h`) and as low-high-low glides (`*_lhl`). The session list `svd_sessions_v2.csv` has 268
candidate sessions. Each speaker contributes one session (the lowest session id). Sessions are
grouped by sex and age band (under-18, 18-29, 30-44, 45-59, 60-plus), ordered by
`sha256("svd-egg-v1:<session>")` within each cell, and capped at 50 per cell.

Each session then keeps only the tasks the analyzer can score. A task is dropped when its
speech is shorter than the analyzer's minimum (`MIN_DURATION_SECONDS`, 1.0 s), read from the
CSL header and the member size, or when the EGG reference below marks every frame ambiguous,
so no frame is left to score. Of the 1608 candidate rows, 680 are shorter than 1.0 s and 9
have no usable reference frame. 35 sessions keep none of their tasks and contribute no rows.

**Run unknown** — `benchmarks.manifest_svd_egg` (Saarbrücken Voice Database task selection). Numbers last changed on 2026-11-08 in `d3123da9`.

| Class | Sex | Rows | Dropped |
| --- | --- | ---: | ---: |
| high | female | 240 | 153 of 393 |
| high | male | 262 | 149 of 411 |
| glide | female | 206 | 187 of 393 |
| glide | male | 211 | 200 of 411 |

**Run unknown** — `benchmarks.manifest_svd_egg` (Saarbrücken Voice Database session selection). Numbers last changed on 2026-11-08 in `f09e44d0`.

| Sex | under-18 | 18-29 | 30-44 | 45-59 | 60-plus | Sessions |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| female | 14 | 50 | 32 | 21 | 14 | 131 |
| male | 5 | 50 | 50 | 21 | 11 | 137 |

`healthy.zip` holds 687 of the 869 sessions that `overview.csv` labels normal; the other 182
are absent from the archive.

## Download

`svd_sessions_v2.csv` lists the 268 sessions with sex, age band and the kept tasks; birth and
recording dates and every health or diagnosis field stay out. `python -m benchmarks.download
--suite svd-egg` reads the central directory of `healthy.zip`, hashes the sorted (name,
CRC-32, size) rows of the 1838 selected members and refuses the archive unless the SHA-256
equals `svd.MEMBERS_SHA256`. It writes those rows to
`benchmarks/.cache/downloads/svd_healthy.json` (temporary file, then rename) and fetches only
the selected members with HTTP range requests, retrying a truncated range. zipfile checks
each member's CRC-32 as it decompresses. `python -m benchmarks.validation.svd select`
rewrites the session list from the archive and prints the hash to pin; it reads every
candidate's speech header and EGG member to apply the task rule. A CSL FORMDS16
reader decodes the 50 kHz `.nsp` speech and `.egg` channels.

## Reference and scoring

The reference is the shared EGG helper (`egg_f0.py`, method `egg_f0_degg_praat_agreement_v2`,
50 to 1200 Hz) on a 10 ms grid that starts 10 ms in. Frames where the dEGG cycle F0 and Praat
autocorrelation on the band-passed EGG are both voiced and agree within 50 cents take the dEGG
value; frames where both are unvoiced count as unvoiced; the rest are masked. Normalizing a
row (`svd_reference.py`) derives the track from the cached EGG into a `.egg-f0.json` sidecar, and rewrites a
sidecar that another method wrote. The analyzer track is read at the nearest frame within
half a step and scored with the PTDB-TUG frame metrics; masked frames are dropped and counted.

`python -m benchmarks.validation.svd_report <run_dir> --json <out.json> --markdown <out.md>`
writes octave-error and gross-error rates on the high vowels by sex, age band and task, the
glide summary and V/UV agreement, with row, session and frame counts and session-bootstrap
95% intervals.

## Results

One run on 8 Nov 2026 (`20261108T204231Z-dd5b301cd`, clean tree, Mac): 919 of 919 rows scored,
no failures, 104 s wall. The analyzer's octave errors are rare on both high vowels and glides.
Gross errors are almost all octave errors.

- High vowels: octave-error rate 0.31% (95% interval 0.04 to 0.67%), 0.14% for women and 0.47%
  for men, over the frames both tracks call voiced among 64,052 scored frames. The largest cell is men aged 18-29 at 1.33% (0.00 to 3.23%,
  95 rows from 40 sessions). Seven of the ten sex and age cells have no octave error.
- Glides: octave-error rate 0.63% (0.18 to 1.20%) over 417 rows, highest on /i/ at 1.02%.
- V/UV agreement on unmasked frames is at least 99.78% in every class and sex. The reference
  masks 8 to 11% of frames, about ten per row at the edges, where Praat's 120 ms window at
  a 50 Hz floor reads the first and last ~50 ms as unvoiced and the dEGG reads them as voiced.

A cell with no errors gets a 0.00 to 0.00% interval, because resampling sessions cannot
produce an error none of them had. Such an interval does not bound the cell's rate.

### High vowels by sex and age band

**Run** — `benchmarks.run` and `benchmarks.validation.svd_report` (Saarbrücken Voice Database) on 2026-11-08 at `dd5b301cd`.

| Group | Rows | Sessions | Frames | octave_error_rate | 95% CI | gross_pitch_error_rate | 95% CI |
| --- | --- | --- | --- | --- | --- | --- | --- |
| all | 502 | 209 | 64052 | 0.31% | 0.04 to 0.67% | 0.33% | 0.06 to 0.70% |
| female | 240 | 100 | 30519 | 0.14% | 0.00 to 0.42% | 0.14% | 0.00 to 0.42% |
| male | 262 | 109 | 33533 | 0.47% | 0.00 to 1.08% | 0.51% | 0.04 to 1.12% |
| female:18-29 | 88 | 37 | 10591 | 0.40% | 0.00 to 1.32% | 0.40% | 0.00 to 1.32% |
| female:30-44 | 68 | 27 | 8981 | 0.00% | 0.00 to 0.00% | 0.00% | 0.00 to 0.00% |
| female:45-59 | 36 | 16 | 4692 | 0.00% | 0.00 to 0.00% | 0.00% | 0.00 to 0.00% |
| female:60-plus | 33 | 13 | 4375 | 0.00% | 0.00 to 0.00% | 0.00% | 0.00 to 0.00% |
| female:under-18 | 15 | 7 | 1880 | 0.00% | 0.00 to 0.00% | 0.00% | 0.00 to 0.00% |
| male:18-29 | 95 | 40 | 11860 | 1.33% | 0.00 to 3.23% | 1.33% | 0.00 to 3.23% |
| male:30-44 | 96 | 39 | 11989 | 0.01% | 0.00 to 0.03% | 0.01% | 0.00 to 0.03% |
| male:45-59 | 44 | 19 | 5992 | 0.00% | 0.00 to 0.00% | 0.00% | 0.00 to 0.00% |
| male:60-plus | 21 | 8 | 3051 | 0.00% | 0.00 to 0.00% | 0.43% | 0.00 to 1.41% |
| male:under-18 | 6 | 3 | 641 | 0.00% | 0.00 to 0.00% | 0.00% | 0.00 to 0.00% |

### High vowels by vowel

**Run** — `benchmarks.run` and `benchmarks.validation.svd_report` (Saarbrücken Voice Database) on 2026-11-08 at `dd5b301cd`.

| Group | Rows | Sessions | Frames | octave_error_rate | 95% CI | gross_pitch_error_rate | 95% CI |
| --- | --- | --- | --- | --- | --- | --- | --- |
| a_h | 152 | 152 | 19270 | 0.22% | 0.00 to 0.67% | 0.22% | 0.00 to 0.67% |
| i_h | 191 | 191 | 24806 | 0.35% | 0.00 to 0.99% | 0.41% | 0.00 to 1.03% |
| u_h | 159 | 159 | 19976 | 0.36% | 0.00 to 1.08% | 0.36% | 0.00 to 1.08% |

### Glides

**Run** — `benchmarks.run` and `benchmarks.validation.svd_report` (Saarbrücken Voice Database) on 2026-11-08 at `dd5b301cd`.

| Group | Rows | Sessions | Frames | octave_error_rate | 95% CI | gross_pitch_error_rate | 95% CI |
| --- | --- | --- | --- | --- | --- | --- | --- |
| all | 417 | 165 | 58449 | 0.63% | 0.18 to 1.20% | 0.64% | 0.19 to 1.21% |
| female | 206 | 79 | 28291 | 0.59% | 0.05 to 1.62% | 0.59% | 0.05 to 1.62% |
| male | 211 | 86 | 30158 | 0.67% | 0.09 to 1.41% | 0.67% | 0.09 to 1.41% |
| a_lhl | 135 | 135 | 18408 | 0.82% | 0.02 to 2.09% | 0.82% | 0.02 to 2.09% |
| i_lhl | 144 | 144 | 20313 | 1.02% | 0.17 to 2.28% | 1.04% | 0.19 to 2.30% |
| u_lhl | 138 | 138 | 19728 | 0.05% | 0.00 to 0.13% | 0.05% | 0.00 to 0.13% |

### V/UV agreement on unmasked frames

**Run** — `benchmarks.run` and `benchmarks.validation.svd_report` (Saarbrücken Voice Database) on 2026-11-08 at `dd5b301cd`.

| Group | Rows | Sessions | Frames | vuv_agreement | 95% CI | missing_rate | 95% CI | masked_share | 95% CI |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| glide:female | 206 | 79 | 28291 | 99.88% | 99.76 to 99.97% | 0.04% | 0.00 to 0.10% | 10.72% | 8.40 to 13.59% |
| glide:male | 211 | 86 | 30158 | 99.78% | 99.62 to 99.91% | 0.12% | 0.03 to 0.23% | 8.37% | 7.44 to 9.37% |
| high:female | 240 | 100 | 30519 | 99.94% | 99.84 to 100.00% | 0.00% | 0.00 to 0.00% | 10.14% | 8.53 to 12.10% |
| high:male | 262 | 109 | 33533 | 99.98% | 99.94 to 100.00% | 0.02% | 0.00 to 0.06% | 8.68% | 7.76 to 9.83% |
