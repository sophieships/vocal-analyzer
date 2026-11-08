# svd-egg suite

`svd-egg` scores pitch tracking against the electroglottograph (EGG) channel of the
Saarbrücken Voice Database (Zenodo 16874898, CC-BY-4.0). It is exploratory: no baseline is
blessed and the rows carry no `expected_values`.

## Rows

Manifest `svd-egg-v2` holds 919 rows from 268 healthy sessions: /a/, /i/ and /u/ at high
pitch (`*_h`) and as low-high-low glides (`*_lhl`). Each speaker contributes one session (the
lowest session id). Sessions are grouped by sex and age band (under-18, 18-29, 30-44, 45-59,
60-plus), ordered by `sha256("svd-egg-v1:<session>")` within each cell, and capped at 50 per
cell.

Each session then keeps only the tasks the analyzer can score. A task is dropped when its
speech is shorter than the analyzer's minimum (`MIN_DURATION_SECONDS`, 1.0 s), read from the
CSL header and the member size, or when the EGG reference below marks every frame ambiguous,
so no frame is left to score. Of the 1608 candidate rows, 680 are shorter than 1.0 s and 9
have no usable reference frame. 35 sessions keep none of their tasks and contribute no rows.

| Class | Sex | Rows | Dropped |
| --- | --- | ---: | ---: |
| high | female | 240 | 153 of 393 |
| high | male | 262 | 149 of 411 |
| glide | female | 206 | 187 of 393 |
| glide | male | 211 | 200 of 411 |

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
