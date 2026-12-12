# Data notices

The code in this repository is MIT-licensed (see [LICENSE](LICENSE)). Some committed files
contain or are computed from third-party speech datasets. This file lists, for each dataset,
what the repository ships that comes from it, the dataset's license, and the attribution
that license asks for. Benchmark audio is downloaded at run time and is not committed; the
CMU ARCTIC recordings below (one utterance and the three joined in the web app's sample) are
the only third-party corpus audio in the repository. The one other third-party recording, a
speech fixture copied from whisper.cpp, is described in
[`web/browser-speech/README.md`](web/browser-speech/README.md).

"Ships in the wheel" means the file is in the Python package built from `pyproject.toml`.
The browser release also carries those two `src/` JSON files, in its `application.zip`.
This file travels with them and with the sample recording: in the wheel's
`.dist-info/licenses/`, in `application.zip` and the corresponding-source archive, and in
the web app build as `licenses/DATA-NOTICES.md`, which the browser release's "Source and
licenses" page links.

## CMU ARCTIC

- Source: <http://festvox.org/cmu_arctic/>, voices slt, bdl, clb, rms and jmk (release 0.95)
  and the bdl, jmk and slt originals with EGG channels.
- License: the CMU ARCTIC license. The full text is the slt voice package's `COPYING`,
  Copyright (c) 2003 Carnegie Mellon University, copied unchanged:
  [`src/vocal_analyzer/web/static/licenses/cmu-arctic-COPYING.txt`](src/vocal_analyzer/web/static/licenses/cmu-arctic-COPYING.txt).
  The bdl and jmk packages carry the same text. The clb and rms packages carry the same terms
  with 2005 and 2004 copyright notices.
  It permits any use if the copyright notice, conditions and disclaimer are kept, every
  modification is clearly marked, and the original authors' names are not deleted.
- Authors: the CMU ARCTIC databases were built by John Kominek and Alan W Black at the
  Language Technologies Institute, Carnegie Mellon University.
- Copies of the slt recording `arctic_a0001` in this repository:
  - `spikes/fixtures/cmu-slt-a0001.wav`: unmodified.
  - `spikes/fixtures/cmu-slt-a0001-mono.mp3` and `spikes/fixtures/cmu-slt-a0001-stereo-44100.mp3`:
    **modified** (MP3-encoded; the stereo file is also resampled to 44.1 kHz with a second
    channel scaled by 0.8). `spikes/fixtures/README.md` gives the commands.
  - `tests/fixtures/rust_core/replay_inputs.npz.xz`: **modified**. It holds the recording
    upsampled to 48 kHz and 44.1 kHz as float32 samples, beside synthetic signals and the JFK
    clip (`tests/test_rust_core/replay.py`).
  - `tests/fixtures/storage/vab/browser-backup-substitute-v1-preview-20260923.vab` and
    `browser-backup-substitute-v2-main-3218a0d9.vab`: browser backup files that embed the
    WAV unmodified; the v2 file also embeds a **modified** copy, resampled to 48 kHz and
    repeated to 15 s, as a recorded live session. `browser-backup-substitute-v3-main-0a7b0280.vab`
    holds no audio.
- Other slt material: `web/app/sample/sample.wav` is a **modified** copy, the utterances
  `arctic_a0001`, `arctic_a0002` and `arctic_a0003` joined end to end; `web/app/sample/reading.json`
  is its analysis. The web app ships the license text at `licenses/cmu-arctic-COPYING.txt`,
  listed on its "Source and licenses" page.
- Computed from the corpus: `benchmarks/validation/arctic_egg_reference_v1.json` (F0 tracks
  derived from the EGG channel) and the per-file measurements in `benchmarks/baselines/`.

## PVQD (Perceptual Voice Qualities Database)

- Source: Walden, Patrick R. (2022), "Perceptual Voice Qualities Database (PVQD)", Mendeley
  Data, V4, <https://doi.org/10.17632/9dz247gnyb.4>. Institutions: Monmouth University and the
  Voice Foundation.
- License: Creative Commons Attribution 4.0 International,
  <https://creativecommons.org/licenses/by/4.0/>.
- What the repository ships, all changed from the original (no audio and no rating values
  are committed):
  - `benchmarks/validation/pvqd_rated_manifest_v1.json` (in the repository only): file ids,
    file names, rating-file aliases, SHA-256 digests and sizes of 296 PVQD recordings.
  - `src/vocal_analyzer/perception/artifacts/pvqd_voice_quality_v4.json` (Python wheel),
    `rust/crates/vocal-core/assets/pvqd_voice_quality_v4.json` (native and WebAssembly core)
    and `benchmarks/perception/pvqd_voice_quality_v4_report.json` (in the
    repository only): a ridge model trained on this project's acoustic features against the mean
    PVQD CAPE-V ratings, and its training report.
  - Per-file measurements in `benchmarks/baselines/public/pvqd-*`.
- Attribution: "Contains data adapted from the Perceptual Voice Qualities Database (PVQD),
  Patrick R. Walden, Mendeley Data V4, doi:10.17632/9dz247gnyb.4, licensed under CC BY 4.0
  (https://creativecommons.org/licenses/by/4.0/). Changes: the files listed above are
  manifests, measurements and a model computed from the dataset."

## LibriSpeech

- Source: LibriSpeech ASR corpus, <https://www.openslr.org/12/> (SLR12), prepared by Vassil
  Panayotov with the assistance of Daniel Povey; reference: V. Panayotov, G. Chen, D. Povey
  and S. Khudanpur, "Librispeech: an ASR corpus based on public domain audio books",
  ICASSP 2015.
- License: CC BY 4.0, <https://creativecommons.org/licenses/by/4.0/>.
- What the repository ships: `src/vocal_analyzer/engine/artifacts/resonance_scale_templates_v1.json`
  (ships in the wheel), 64 resonance-scale templates computed from 40 speakers of
  `dev-clean`; the held-out results in `benchmarks/RESONANCE_SCALE.md` and
  `benchmarks/RESONANCE_SCALE_CHECKS.md`; and
  the aggregate phone-aligner results in `benchmarks/PHONE_ALIGNER.md`.
- The phone-aligner benchmark also uses LibriSpeech Alignments by Loren Lugosch (Zenodo,
  version 1.0, <https://doi.org/10.5281/zenodo.2619474>, CC BY 4.0); only aggregate scores
  derived from them are committed.
- Attribution: "Contains data derived from the LibriSpeech ASR corpus (Panayotov, Chen, Povey
  and Khudanpur, openslr.org/12) and from LibriSpeech Alignments (Lugosch,
  doi:10.5281/zenodo.2619474), both licensed under CC BY 4.0
  (https://creativecommons.org/licenses/by/4.0/). Changes: templates and scores computed from
  the corpus; no audio or alignments are included."

## PTDB-TUG (Pitch Tracking Database from Graz University of Technology)

- Source: <https://www.spsc.tugraz.at/databases-and-tools/ptdb-tug-pitch-tracking-database-from-graz-university-of-technology.html>.
  The page asks users to cite G. Pirker, M. Wohlmayr, S. Petrik and F. Pernkopf, "A Pitch
  Tracking Corpus with Evaluation on Multipitch Tracking Scenario", Interspeech 2011,
  pp. 1509–1512.
- License: the database is made available under the Open Database License (ODbL) 1.0,
  <https://opendatacommons.org/licenses/odbl/1-0/>; rights in its individual contents are
  licensed under the Database Contents License 1.0, <https://opendatacommons.org/licenses/dbcl/1-0/>.
- What the repository ships: `benchmarks/validation/ptdb_tug_rows_female.tsv` and
  `ptdb_tug_rows_male.tsv` (speaker and utterance ids, SHA-256 digests and sizes of reference
  F0 files), and the expected pitch values (per-file mean and median F0 computed from the
  reference F0 frames) in the `gold-standard-*` results under `benchmarks/baselines/public/`.
  This project treats those values as Produced Works under ODbL §4.5
  (`benchmarks/validation/CORPUS_SOURCING.md`).
- Notice (ODbL §4.3): "Contains information from
  [PTDB-TUG](https://www.spsc.tugraz.at/databases-and-tools/ptdb-tug-pitch-tracking-database-from-graz-university-of-technology.html),
  which is made available here under the
  [Open Database License (ODbL)](https://opendatacommons.org/licenses/odbl/1-0/)."

## Saarbrücken Voice Database (SVD)

- Source: Pützer, Manfred and Barry, William J. (2008), "Saarbruecken Voice Database",
  Zenodo, <https://doi.org/10.5281/zenodo.16874898>.
- License: CC BY 4.0, <https://creativecommons.org/licenses/by/4.0/>.
- What the repository ships: `benchmarks/validation/svd_sessions_v2.csv` (session id, sex,
  age band and the tasks used, for the selected healthy sessions) and the aggregate results in
  `benchmarks/validation/SVD_EGG.md`. No audio, diagnoses or dates are committed.
- Attribution: "Contains data derived from the Saarbruecken Voice Database, Manfred Pützer and
  William J. Barry, doi:10.5281/zenodo.16874898, licensed under CC BY 4.0
  (https://creativecommons.org/licenses/by/4.0/). Changes: a selection of session metadata and
  measurements computed from the recordings."

## SpAA-LAB Vowels

- Source: Pasquale Bottalico (2025), "SpAA-LAB/Vowels-Recordings: Vowels", Zenodo,
  <https://doi.org/10.5281/zenodo.17611711>.
- License: CC BY 4.0, <https://creativecommons.org/licenses/by/4.0/>.
- What the repository ships: per-file measurements in the `sustained-vowel-*`,
  `gold-standard-*` and `world-resynth-*` results under `benchmarks/baselines/public/`.
- Attribution: "Contains measurements computed from SpAA-LAB Vowels, Pasquale Bottalico,
  doi:10.5281/zenodo.17611711, licensed under CC BY 4.0
  (https://creativecommons.org/licenses/by/4.0/)."

## Munson–Dolquist 2025

- Source: Benjamin Munson and Devin Dolquist, "Munson and Dolquist (2025) Materials", OSF,
  <https://osf.io/n3twm/>; the accompanying article is in the Journal of Speech, Language, and
  Hearing Research, doi:10.1044/2025_JSLHR-24-00756.
- License: CC BY 4.0 (the OSF project's license), <https://creativecommons.org/licenses/by/4.0/>.
- What the repository ships: per-file measurements and OSF file URLs in
  `benchmarks/baselines/public/munson-dolquist-*` and the report
  `benchmarks/validation/MUNSON_DOLQUIST.md`. The listener ratings stay in the local cache.
- Attribution: "Contains measurements computed from the Munson and Dolquist (2025) materials,
  Benjamin Munson and Devin Dolquist, https://osf.io/n3twm/, licensed under CC BY 4.0
  (https://creativecommons.org/licenses/by/4.0/)."

## vocadito

- Source: Rachel Bittner, Katherine Pasalo, Juan José Bosch, Gabriel Meseguer Brocal and David
  Rubinstein (2021), "vocadito: A dataset of solo vocals with f0, note, and lyric
  Annotations", Zenodo, <https://doi.org/10.5281/zenodo.5578807>.
- License: CC BY 4.0, <https://creativecommons.org/licenses/by/4.0/>.
- What the repository ships: per-file measurements, including summary statistics of the
  dataset's reference F0 annotations, in `benchmarks/baselines/public/vocadito-*`. The audio
  and F0 CSV files stay in the local cache.
- Attribution: "Contains data derived from vocadito, Bittner, Pasalo, Bosch, Meseguer Brocal and
  Rubinstein, doi:10.5281/zenodo.5578807, licensed under CC BY 4.0
  (https://creativecommons.org/licenses/by/4.0/). Changes: measurements and statistics
  computed from the recordings and annotations."

## RAVDESS (Ryerson Audio-Visual Database of Emotional Speech and Song)

- Source: Steven R. Livingstone and Frank A. Russo (2018), "The Ryerson Audio-Visual Database
  of Emotional Speech and Song (RAVDESS): A dynamic, multimodal set of facial and vocal
  expressions in North American English", PLoS ONE 13(5): e0196391,
  <https://doi.org/10.1371/journal.pone.0196391>; data at
  <https://doi.org/10.5281/zenodo.1188976>.
- License: CC BY-NC-SA 4.0, <https://creativecommons.org/licenses/by-nc-sa/4.0/>.
  Non-commercial use only; adaptations are shared under the same license.
- What the repository ships: per-file measurements of the `ravdess_speech` recordings in the
  `public-seed-*` results under `benchmarks/baselines/public/`. The audio stays in the local
  cache.
- Attribution: "Contains data derived from the Ryerson Audio-Visual Database of Emotional
  Speech and Song (RAVDESS) by Livingstone and Russo, doi:10.5281/zenodo.1188976, licensed
  under CC BY-NC-SA 4.0 (https://creativecommons.org/licenses/by-nc-sa/4.0/). Changes:
  measurements computed from the recordings."

## Reed Linguistics Gender and Language Project

- Source: Kara Becker, Sameer ud Dowla Khan and Lal Zimman, "Reed Linguistics Gender and
  Language Project", Harvard Dataverse, release 1.1, <https://doi.org/10.7910/DVN/M1EKER>.
- License: CC BY-NC-SA 4.0, <https://creativecommons.org/licenses/by-nc-sa/4.0/>.
  Non-commercial use only; adaptations are shared under the same license. Files the
  participants did not permit to be shared are restricted, and the benchmark does not
  download them.
- What the repository ships: the SHA-256 of the demographics CSV and of the public WAV
  inventory in `benchmarks/validation/reed_gender.py`, and the aggregate group results in
  `benchmarks/validation/REED_GENDER.md`. No audio, speaker codes, demographic rows or
  per-frame tracks are committed.
- Release discrepancies: the dataset description says data were gathered from 69
  participants, and its universe field says "Young adults (18-30 years old)". The
  demographics CSV has 68 rows, and one birth year falls outside 1980 to 1995. The benchmark does not select or match on age.
- Attribution: "Contains measurements computed from the Reed Linguistics Gender and Language
  Project, Kara Becker, Sameer ud Dowla Khan and Lal Zimman, doi:10.7910/DVN/M1EKER, licensed
  under CC BY-NC-SA 4.0 (https://creativecommons.org/licenses/by-nc-sa/4.0/). Changes:
  aggregate measurements computed from the recordings."

## Other corpora

The licenses of the other benchmark corpora whose per-file measurements are committed
(Thorsten-Voice, CC0 1.0; EmoV-DB, a custom non-commercial license)
are recorded in
[`benchmarks/validation/CORPUS_SOURCING.md`](benchmarks/validation/CORPUS_SOURCING.md) and
[`benchmarks/CORPUS_LICENSES.md`](benchmarks/CORPUS_LICENSES.md).
