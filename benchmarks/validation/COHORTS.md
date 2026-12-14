# Speaker and source overlap

Use the historical sets below for development. Only the separate SVD allocation
has speakers reserved for validation and a final evaluation. Their metadata
establishes task availability. It cannot establish usable voicing, accuracy or
eligibility for every future study.

## Reproduce the audit

Run from a checkout with `make sync` and the [benchmark cache](../../BENCHMARKS.md).
The audit verifies the five CMU ARCTIC 0.95 archives and downloads missing ones
(about 525 MiB in total). It reads prompt lists and label filenames.
The two SVD downloads contain sensitive catalog data. Keep them outside Git,
do not publish them, and remove the temporary directory after the audit.

```sh
work=$(mktemp -d)
export VOCAL_ANALYZER_DATA_DIR="$work/data" VOCAL_ANALYZER_CONFIG_DIR="$work/config"
make bench-cache-link
curl -fsSL https://stimmdb.coli.uni-saarland.de/data/voice_data.csv -o "$work/voice_data.csv"
curl -fsSL --range 17874169804-17881176280 --max-filesize 7006477 \
  https://zenodo.org/api/records/16874898/files/data.zip/content -o "$work/data.tail"
make -s bench-cohorts SVD_METADATA="$work" > "$work/audit.json"
shasum -a 256 "$work/audit.json"
```

The aggregate JSON for the selections at `c2e2bd07c` has SHA-256
`ce62936ac83aeb5c6790dac59ccf7ef38c92b1bb39a3c6874d46528b496af426`.
It includes each selection's full fingerprint. Source keys are the corpus,
canonical speaker and original utterance. Within each corpus, hash sorted
UTF-8 `speaker/prompt` lines joined by newlines without a trailing newline.
A microphone channel, EGG channel, noise condition, pitch edit and reversed
presentation all retain the source identity. Matching prompt IDs alone does
not identify the speaker. Repeated text under different IDs needs a separate
text audit.

## Prior exposure

| Selections | Shared people | Shared sources | Interpretation |
| --- | ---: | ---: | --- |
| PTDB-TUG pitch development 54 and holdout 54 | 18 | 0 | New prompts within speakers |
| PTDB-TUG extra 6 and both pitch sets | 0 | 0 | Two additional people, both previously used |
| SVD calibration 60 and replay 208 | 0 | 0 | The 624 replay trials reuse 208 speakers |
| ARCTIC aligner training 900 and development 60 | 3 | 0 | New prompts within speakers |
| ARCTIC training plus development and evaluation 80 | 0 | 0 | Two unseen speakers for this aligner only |
| ARCTIC evaluation 80 and word masking 40 | 2 | 0 | Both speakers recur before masking exclusions |
| PVQD test folds | Unknown | 0 repeated file IDs | File-level evidence only |

- **PTDB-TUG.** The [pitch selectors](prob_pitch.py) and the six extra prompts
  all occur in the 800-source [vocal weight selection](vocal_weight_prompts.csv).
  The [400-row expansion](ptdb_tug_rows.py) shares 13, 2 and 0 sources with
  development, holdout and extra respectively. All 20 speakers have prior use.
- **ARCTIC.** For bdl, clb and jmk, rank label stems from `arctic_a0101`
  onward by SHA-256 of `dec12/{voice}/{stem}` and take 300 per voice.
  Prompt rows 41–60 are development. For slt and rms, rows 1–40 are
  evaluation and 61–80 are the masking selection. The 30 EGG anchors share
  4, 2, 3 and 0 sources with those groups. Vocal weight shares 103, 6, 4
  and 4. These counts cover the historical alignment pilot, separate from
  the LibriSpeech phone benchmark.
- **PVQD v4.** The [rated manifest](pvqd_rated_manifest_v1.json) has 296 distinct
  rating IDs and audio digests. The model groups by file. With seed zero
  each file occurs once across test folds of 60, 59, 59, 59 and 59. Equal
  audio across training and test folds fails the audit. No verified person
  mapping is available. Do not count files as independent people.
- **SVD.** Join `AufnahmeID` to `SprecherID` before selecting sessions.
  The first 60 lexicographically sorted session IDs were the pilot. All 268
  speakers were used for vocal weight, including 55 pilot and 178 replay
  speakers also in the EGG suite. The [additional repeat and edited
  holds](../VOWEL_SNAPSHOT.md#separate-performances-and-resynthesis) used
  development speakers only. They remain development data.

## Reserved SVD speakers

The [selector](svd_cohorts.py) verifies the primary overview and the ZIP64
directory from Pützer and Barry's [SVD](https://doi.org/10.5281/zenodo.16874898).
The smaller overview inside `healthy.zip` is insufficient. Keep the lowest
eligible normal-labeled session per person with high vowels and glides for
a, i and u and all six EGG partners. After excluding the 268 historical
speakers, 413 remain. Exclude the owner of the first phrase inspected in
`data.zip`. The audit rejects a selected speech file sharing CRC32 and size
with a different or unknown owner. That screen cannot prove waveform uniqueness.

Hash `vocal-analyzer-group-v1/svd/{SprecherID}` with SHA-256. Read the first
eight bytes as an unsigned big-endian integer modulo 100. All sessions of a
person share the remainder. The assignment hash uses sorted tab-separated
speaker, session and partition rows. It must equal
`eff24126df2b8c3351da11990c9141663a35c6a7d54070b16efb33c67a1a84c2`.
Speech manifests use sorted tab-separated member name without `data/`,
eight-digit lowercase CRC32 and byte size. Both use the newline convention above.

| Remainder | Purpose | People | Speech files | Manifest SHA-256 prefix |
| --- | --- | ---: | ---: | --- |
| 0–69 | Development | 273 | 1,638 | `4b6e0ed9f2126716` |
| 70–84 | Validation | 69 | 414 | `3c9c3fe52229015b` |
| 85–99 | Sealed final | 70 | 420 | `c06436de6e184c94` |

## Permitted use and scoring

Follow the [source decisions and notices](CORPUS_SOURCING.md). The columns
below state this project's allowed use for these studies. A public license
alone cannot establish speaker independence or permission for unrelated uses.

| Source | License | Development and fitting | Evaluation |
| --- | --- | --- | --- |
| PTDB-TUG, pinned prompts | ODbL 1.0 and DbCL 1.0 | Pitch development with attribution and database terms | Within-speaker checks only |
| CMU ARCTIC 0.95 | CMU ARCTIC license | Aligner training on the training list with notices | Historical comparisons only |
| PVQD v4 | CC BY 4.0 | Attributed voice-quality fitting on training folds | File-grouped predictions only |
| SVD, Zenodo 16874898 | CC BY 4.0 | Vowel development only on exposed or development groups | Reserved groups only under a frozen protocol |

Before the first held-out run, record the exact revision, eligible manifest
and assignment hashes, all known prior uses, comparator, endpoints, edit seeds,
pitch checks, exclusions, minimum coverage, thresholds and interval method.
Resolve aliases across linked collections before allocation. Exclude unknown
owners and keep separate caches for each partition. Freeze the estimator before
opening final inputs. Count unavailable attempts and retries, score both orders
together and resample people for pooled intervals. If results guide a change,
retire those speakers from future final evaluations. Never redraw a group to
improve a result. No held-out score is needed to reproduce this audit.
