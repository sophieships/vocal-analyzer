# Corpus Sourcing

This file records the source and lane decision for corpora used or considered
by the benchmark validation roadmap. A corpus is eligible for a default
`public-open` or `gold-standard` lane only when the primary source clearly
permits commercial use and redistribution. Corpora marked unresolved stay out
of those default lanes until the terms are captured here.

## Decision table

| Corpus | Primary source | SPDX | Commercial | Redistribution | Lane decision |
| --- | --- | --- | --- | --- | --- |
| CMU ARCTIC | https://www.festvox.org/cmu_arctic/ and the `COPYING` file in each voice package (http://festvox.org/cmu_arctic/cmu_arctic/cmu_us_slt_arctic/COPYING), committed unchanged as `src/vocal_analyzer/web/static/licenses/cmu-arctic-COPYING.txt` | `LicenseRef-CMU-ARCTIC` | Yes | Yes (notice required) | `public-open` eligible |
| CMU ARCTIC WAVEGG originals (bdl, jmk, slt) | http://festvox.org/cmu_arctic/cmu_arctic/orig/ (HTTP only; HTTPS refused on 2026-11-05 and 2026-11-08); `COPYING` inside each ZIP is the CMU ARCTIC license | `LicenseRef-CMU-ARCTIC` | Yes | Yes (notice required) | **Gold-standard lane eligible.** `benchmarks.validation.arctic_egg_derive` downloads the three digest-pinned ZIPs (about 1.1 GB together) and commits only our own derived 10 ms EGG F0 tracks for the 30 suite rows (`arctic_egg_reference_v1.json`); the rows analyze the 0.95 release WAVs, so a run needs only the 0.95 archives. clb and rms have no originals in the Festvox listing. |
| RAVDESS | https://zenodo.org/records/1188976 | `CC-BY-NC-SA-4.0` | No (commercial license is separate) | Attribution + share-alike + non-commercial | `public-extended` only |
| EmoV-DB | https://www.openslr.org/115/, whose license link is https://github.com/numediart/EmoV-DB/blob/master/LICENSE.md | `LicenseRef-EmoV-DB` (custom non-commercial text; no SPDX identifier, and not a Creative Commons license) | No ("Non-commercial Purposes" only; commercial use needs permission from Prof. Sarah Ostadabbas) | Non-commercial only. The text restricts use to "research, teaching, scientific publication and personal experimentation" and states that these "include use of the Dataset to perform benchmarking for purposes of academic or applied research publication"; it does not address redistribution of the audio, so none is committed | `public-extended` only. Read 2026-11-16. |
| Thorsten-Voice 44 kHz | https://datacollective.mozillafoundation.org/datasets/cmm4de9w500ntmh073nx14k7p | `CC0-1.0` | Yes | Yes | `public-open` eligible |
| SpAA-LAB Vowels | https://zenodo.org/records/17611711 | `CC-BY-4.0` | Yes | Yes | `public-open` eligible |
| PTDB-TUG | https://www.spsc.tugraz.at/databases-and-tools/ptdb-tug-pitch-tracking-database-from-graz-university-of-technology.html — ODbL-1.0 (database) plus DbCL-1.0 (contents) per the project page | `ODbL-1.0` | Yes (ODbL §3.1: "These rights explicitly include commercial use, and do not exclude any field of endeavour.") | Attribution + share-alike on publicly redistributed derivative databases (ODbL §4.4) | **Eligible under our reading** that per-entry `expected_values` tables shipped next to code are "Produced Works" (§4.5), not a "Derivative Database" (§4.4(b)). Manifest-side mapping: `license_spdx="ODbL-1.0"`, `commercial_use=True`, `redistribution="attribution"` — the `suite_lane()` classifier has no ODbL-specific branch, so share-alike is enforced by our usage pattern (download-on-demand), not by the classifier. Any future PR that ships a bulk derivative database must release it under ODbL or a compatible license. |
| KEELE (adult passages) | [Zenodo 3921794](https://zenodo.org/records/3921794), `KEELE.zip` (DOI [10.21437/Eurospeech.1995-191](https://doi.org/10.21437/Eurospeech.1995-191)) | Unresolved. Zenodo labels the record "Other (Non-Commercial)" and describes KEELE as "free for noncommercial use". The same record says each corpus in its collection "allows redistribution" and also states "© 2020, Bastian Bechtold. All rights reserved". The original grant from the corpus authors is unverified. | Noncommercial use per the mirror | Original grant unverified | **Research-local only.** The mirror supplies 10 adult passages. `KEELE_mod.zip` is a separate modified release. Audio and supplied labels stay in the local cache. |
| FDA | [University of Edinburgh project page](https://www.cstr.ed.ac.uk/research/projects/fda/) and [original-host archive](https://www.cstr.ed.ac.uk/research/projects/fda/fda_eval.tar.gz) (DOI [10.21437/Eurospeech.1993-241](https://doi.org/10.21437/Eurospeech.1993-241)) | Unresolved. The host describes files "used in the evaluation of fundamental frequency determination algorithms" and states "Unless explicitly stated otherwise, all material is copyright © The University of Edinburgh". | Unverified. The host offers the files for research evaluation. | Permission unverified | **Research-local only.** The archive supplies 100 utterances. Audio and supplied labels stay in the local cache. |
| PVQD | https://data.mendeley.com/datasets/9dz247gnyb/4 (Walden, Monmouth University, Voice Foundation) | `CC-BY-4.0` | Yes | Yes (attribution required) | **Gold-standard lane eligible.** The `pvqd-pilot` suite now downloads the full 296-file human-rated connected-speech cohort through the Mendeley public API and verifies file-level SHA256/size metadata. |
| Munson–Dolquist 2025 | https://osf.io/n3twm/ (Munson and Dolquist, JSLHR, DOI 10.1044/2025_JSLHR-24-00756) | `CC-BY-4.0` | Yes | Yes (attribution required) | **`public-open` eligible.** The `munson-dolquist` suite downloads all 242 WAVs on demand and checks each against its SHA256 in the OSF listing, whose digest is pinned; the stimulus manifest built in the cache at download time carries the workbook's acoustics and listener shares for the offline report only. Speakers gave explicit public-sharing consent. |
| Palette of Transmasculine Voices | https://doi.org/10.13020/0fas-n510 (University of Minnesota) | `CC-BY-NC-ND-3.0-US` | No | Non-commercial with attribution, no derivatives | **Research-local only.** The opt-in `palette` suite reads 540 sentence WAVs and their paired Praat TextGrids. The archive includes the public-sharing consent form. Do not identify or contact speakers. |
| Reed Gender and Language Project | [Harvard Dataverse release 1.1](https://doi.org/10.7910/DVN/M1EKER) | `CC-BY-NC-SA-4.0` | No | Attribution, non-commercial use and share-alike for eligible public material | **Research-local only.** [Reed EGG and formant study](REED_GENDER.md) downloads individual public files. Restricted recordings lack participant permission to share. Audio, copied tables and derived tracks stay local. |
| OPENGLOT I–IV | [Publisher's repository and research-use terms](https://research.spa.aalto.fi/projects/openglot/), [publication](https://doi.org/10.1016/j.specom.2019.01.005) | `LicenseRef-OPENGLOT-Research-Citation` | Research use with citation | Unverified | **Research-local.** `make bench-openglot` fetches five SHA-256-pinned ZIPs (183 MB total) into the benchmark download cache. The repository holds our code and aggregate measurements. Source media, tables, and per-clip run artifacts stay local. [OPENGLOT validation report](OPENGLOT.md) |
| Saarbrücken Voice Database (SVD) | Zenodo mirror https://zenodo.org/records/16874898 — original creators Manfred Pützer (project leader) and William J. Barry at the Institute of Phonetics, Saarland University (the institute itself has since been dissolved); Zenodo record contributed by René Hosch, Essen University Hospital; browse UI at https://stimmdb.coli.uni-saarland.de | `CC-BY-4.0` | Yes | Yes (attribution required) | **`public-open` eligible; `svd-egg` suite** (#1365). Download-on-demand from the Zenodo record: selected `healthy.zip` members are read with HTTP range requests after one committed SHA-256 over their names, CRC-32 and sizes matches the archive. Committed rows carry session id, sex, age band and our computed numbers; birth and recording dates and every diagnosis or pathology field stay out because diagnoses are attached to voices. No participant consent text was recovered; the site describes clinical research use. Audio may ship as CC-BY fixtures with attribution; none are committed. |
| Stable Vowel Corpus | https://zenodo.org/records/10228174 | `CC-BY-NC-ND-4.0` | No | Non-commercial, no derivatives | **Blocked from the default gold-standard lane.** Private-local review only unless a separate license permits commercial redistribution and derivative fixture use. |
| AVID v4 | [Zenodo 10524873](https://doi.org/10.5281/zenodo.10524873) | `CC-BY-4.0` | Yes | Yes (attribution required) | **Exploratory local suite.** `make bench-avid` verifies and caches the 9,947,986,886-byte ZIP, reads selected members, and keeps all source data and per-row results local. See [AVID](AVID.md) for the method. |
| Hillenbrand 1995 vowels | http://homepages.wmich.edu/~hillenbr/voweldata.html (unreachable in November 2026). The suite downloads the copy pinned at commit `7fee5b5` of https://github.com/santiagobarreda/hillenbrand_et_al_1995, whose [README](https://github.com/santiagobarreda/hillenbrand_et_al_1995/blob/7fee5b548ad3898b1d0be3755253f1cb33ad083d/README.md) says "Hosted with permission from Jim Hillenbrand". Usage-rights row 1 of the [corpus survey #1363](https://github.com/sophieships/vocal-analyzer/issues/1363). | **None for the data.** The data files open with "(c) 1995 James Hillenbrand". The mirror repository's MIT license covers the mirror's own code. | Unknown | Computed aggregate results only | **`research-local`**, download on demand and compare descriptively. Audio and source tables stay in the local cache; the repository holds aggregate results only. See the [validation report](HILLENBRAND.md). |
| CSTR VCTK 0.92 | [Edinburgh DataShare, DOI 10.7488/ds/2645](https://datashare.ed.ac.uk/handle/10283/3443), [release license](https://datashare.ed.ac.uk/bitstreams/956a1688-0b59-428c-8a2f-10837433dde3/download) | `CC-BY-4.0` | Yes | Yes, with attribution and changes marked | **`vctk-continuity` only.** Local testing uses a SHA-256-pinned ZIP64 index and HTTPS byte ranges for selected mic1 members. Extraction checks ZIP CRC-32 and FLAC format. Cache reuse checks SHA-256 against provenance tied to the pinned members. No VCTK audio or copied metadata tables are tracked. This release has no acoustic reference values. See the [suite page](VCTK.md). |
| VoiceSauce | https://phonetics.ucla.edu/voicesauce/ | methodology/tool reference | N/A | N/A | **Methodology/cross-tool reference only.** Do not add a MATLAB dependency or redistribute VoiceSauce outputs as a public corpus without a separate source-data license. |
| openSMILE | https://audeering.github.io/opensmile/ | methodology/tool reference | N/A | N/A | **Offline-export comparator only.** Do not add an openSMILE runtime dependency to the default benchmark harness; convert selected outputs into the CSV schema documented in `VOICE_QUALITY_OFFLINE_EXPORT.md`. |
| Vocadito | https://zenodo.org/records/5578807 (Bittner et al. 2021) | `CC-BY-4.0` | Yes | Yes (attribution required) | **`vocadito` suite.** The 58 MB ZIP is downloaded on demand and pinned by SHA-256; audio and F0 CSVs stay in the local cache. |
| Project-generated WORLD resyntheses | `generated://vocal-analyzer/world-resynth-v1` from `benchmarks.validation.world_resynth` (pyworld MIT, WORLD BSD-3-Clause) | source license: `LicenseRef-CMU-ARCTIC`, `CC0-1.0` or `CC-BY-4.0` | Yes | Follows the source recording | **`world-resynth` suite.** Generated on demand from CMU ARCTIC, Thorsten and SpAA-LAB recordings; generated audio is not committed. |
| Project-generated KlattGrid fixtures | `generated://vocal-analyzer/synthetic-formants-v1` from `benchmarks.validation.synthetic_formants` | `MIT` | Yes | Yes | **Gold-standard lane eligible.** Deterministic generated WAVs are materialized on demand; raw generated audio is not committed. Synthetic rows are acoustic pipeline checks only, not natural-speech validation. |

## Current decisions (as of 2026-05-07)

- Pitch anchor for gold-standard lanes: **PTDB-TUG** (ODbL-1.0), via
  download-on-demand. The v0.4 adapter downloads selected official per-file
  MIC WAVs plus paired REF `.f0` sidecars for 24 rows across six female and
  six male speakers. It commits REF-derived expected values, SHA256/size
  identity, source URLs, and aggregate frame-level metrics only; raw MIC/REF
  files stay in local cache. The REF checks are acoustic F0 extraction checks,
  not perceptual, listener, gender-classification, clinical, speaker-identity,
  or outcome validation.
- PTDB-TUG expansion study (#1367): 400 rows, 20 prompts from each of the 20
  speakers, each downloading its MIC WAV, REF `.f0` and raw LAR EGG WAV on
  demand into the local cache. The repository commits the row selection with
  REF SHA-256 and size (`ptdb_tug_rows_{female,male}.tsv`), source URLs, and
  our own aggregate figures (`benchmarks/PTDB_EXPANSION.md`); no PTDB-TUG
  audio, REF table or per-frame values.
- Voice-quality cross-check and perception model: **PVQD** (CC-BY-4.0), with
  **SVD** (CC-BY-4.0) as an extended-severity companion candidate.
- Natural-speech voice-quality/timbre cohort: **PVQD v4** (CC-BY-4.0), via
  Mendeley Data public API metadata. The `pvqd-pilot` suite now carries all
  296 files with published human CAPE-V/GRBAS ratings. It commits only
  manifest metadata, file IDs, SHA256 hashes, sizes, source DOI/version,
  rating-file aliases, and provenance-writing code; raw audio remains in the
  local benchmark cache. The acoustic benchmark rows are continuity coverage;
  the perceptual claim is limited to the separately blessed PVQD CAPE-V
  voice-quality model artifact and is not perceived-gender, diagnostic,
  pathology, clinical, or outcome validation.
- Formant anchor for gold-standard lanes: **SpAA-LAB Vowels** (CC-BY-4.0),
  via the Zenodo archive already used by the sustained-vowel continuity lane.
  The v0.3 gold-standard rows compare review-pinned whole-recording acoustic
  F1/F2/F3 medians only. Those values come from the reviewed
  sustained-vowel-v15-clean-provenance benchmark run on licensed audio, not
  from independent published formant tables. They are additive to the
  sustained-vowel continuity baseline and are not perception,
  gender-classification, or clinical validation.
- Synthetic formant and voice-quality anchors: **project-generated Praat
  KlattGrid fixtures** under MIT. The v0.5 gold-standard suite adds 12
  known-resonance formant rows and 3 seeded-noise voice-quality smoke-check
  rows. These are reproducible acoustic pipeline checks, not natural-speech,
  perceptual, listener, gender-classification, diagnostic, pathology, or
  clinical validation.
- External voice-quality corpora: **PVQD** and the **SVD Zenodo mirror** are
  license-clean candidates for default or extended voice-quality lanes. PVQD
  now supplies the first external human-rating target set for a voice-quality
  perception model; SVD remains a future companion for broader severity
  coverage.
  **Stable Vowel Corpus** remains blocked from public/gold defaults because
  CC-BY-NC-ND forbids commercial and derivative use. **VoiceSauce** remains a
  methodology/cross-tool reference with no MATLAB dependency in the benchmark
  harness. The current comparator path uses the documented offline-export CSV
  workflow in `VOICE_QUALITY_OFFLINE_EXPORT.md`; checked-in openSMILE
  eGeMAPSv02 rows externally anchor local jitter/shimmer for the synthetic
  voice-quality fixtures, while CPPS remains an analyzer-captured continuity
  seed until a VoiceSauce/COVAREP-style export is added.

Manifest metadata classifies suites in the public harness. The research-local
Hillenbrand suite runs through its dedicated Make target.

## Hillenbrand archive cache

Run `make bench-hillenbrand` to fetch the pinned 21.7 MB archive on demand.
It is kept with the other downloaded archives as
`benchmarks/.cache/downloads/hillenbrand.zip`. The suite verifies SHA-256 on
every run and reads the audio and tables directly from the ZIP. Keep the cache
local. The default report and per-token diagnostics
are written to `benchmarks/.artifacts/hillenbrand`.

## Connected-speech companion studies

- Run `make bench-munson-dolquist` to fetch the pinned OSF listing, workbook and WAVs
  from a cold cache. Then run `make bench-munson-dolquist-report RUN_DIR=<run-directory>`.
  The batch run uses the OSF folder ZIP and verifies the length and SHA-256 of each WAV
  against the pinned listing before writing it to the corpus cache.
  The two unrated WAVs are continuity rows. The report pairs workbook acoustics by
  filename when both measurements exist. Its listener association is offline and
  supplies no target or tolerance. The F0 and acoustic VTL definitions and the
  resynthesis conditions are documented in the [study](https://doi.org/10.1044/2025_JSLHR-24-00756).
- Run `make bench BENCH_ARGS="--suite palette"` for the research-local continuity
  run and `make bench-palette-vowels RUN_DIR=<run-directory>` for the comparison
  against the TextGrid phone intervals. The intervals supply timing and ARPAbet
  labels. The report recomputes both formant measurements from the pinned WAVs
  using the run's corridor setting. The 186,965,639-byte ZIP is downloaded
  directly without an account and pinned by
  SHA-256 in `benchmarks/manifest_palette.py`.
- Both studies use the ignored benchmark download, corpus and normalization caches.
  Keep the audio, workbook, annotations and per-recording artifacts local. Palette
  baseline paths resolve inside the ignored `benchmarks/private_local/palette/`
  directory.

## KEELE and FDA local pitch validation

Place both original archives in `benchmarks/.cache/downloads/research-local/`.
The adapter checks the archive sizes and pinned SHA-256 hashes before reading
the speech, KEELE EGG and reference members. The downloads total 39,879,246 bytes.
The study runs outside the default suites and baseline registry.
The [KEELE and FDA study report](KEELE_FDA.md) records the aggregate measurements.

```sh
cache=benchmarks/.cache/downloads/research-local
mkdir -p "$cache"
curl -fL --max-filesize 22782212 'https://zenodo.org/records/3921794/files/KEELE.zip?download=1' -o "$cache/KEELE.zip"
curl -fL --max-filesize 17097034 'https://www.cstr.ed.ac.uk/research/projects/fda/fda_eval.tar.gz' -o "$cache/fda_eval.tar.gz"
make bench-keele-fda
```

Use `KEELE_FDA_ARGS="--output path/to/results.json"` to save the aggregate
JSON. The command uses the shipped adaptive pitch estimator and PTDB-TUG
frame metrics with a 10 ms hop. KEELE is scored at its label times. FDA F0 is
interpolated at the analyzer's frame times between events within each
uninterrupted contour. Gaps are scored as unvoiced. Its original
reference floor is 50 Hz for the male speaker and 120 Hz for the female
speaker, so the latter offers no female vocal fry coverage.

KEELE's primary scores exclude both negative-F0 uncertainty states. The adapter
restores the original speech-only flag of −1 from the mirror's −20,000 value.
The JSON reports the states separately and shows the effect of counting them
as unvoiced. It reports the three high-F0 passages separately and checks the
supplied 250–300 Hz annotations against raw EGG cycle spacing and
autocorrelation. The report covers both directions of octave disagreement.
Corpus materials stay in the research-local cache, and no thresholds are
set from this study.

## References

- ODbL 1.0 — https://opendatacommons.org/licenses/odbl/1-0/
- DbCL 1.0 — https://opendatacommons.org/licenses/dbcl/1-0/
- CC-BY 4.0 — https://creativecommons.org/licenses/by/4.0/
- PVQD publication — Walden, P. R. (2022). Perceptual Voice Qualities Database (PVQD): Database Characteristics. _Journal of Voice_, 36(6), 875.e15–875.e23. https://doi.org/10.1016/j.jvoice.2020.09.004
- PTDB-TUG publication — Pirker, G., Wohlmayr, M., Petrik, S., & Pernkopf, F. (2011). A Pitch Tracking Corpus with Evaluation on Multipitch Tracking Scenario. _Interspeech 2011_.
- Hillenbrand publication — Hillenbrand, J., Getty, L. A., Clark, M. J., & Wheeler, K. (1995). Acoustic characteristics of American English vowels. _The Journal of the Acoustical Society of America_, 97(5), 3099–3111.
