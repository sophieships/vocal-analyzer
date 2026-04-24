# Corpus Sourcing

This file records the source and lane decision for corpora used or considered
by the benchmark validation roadmap. A corpus is eligible for a default
`public-open` or `gold-standard` lane only when the primary source clearly
permits commercial use and redistribution. Corpora marked unresolved stay out
of those default lanes until the terms are captured here.

## Decision table

| Corpus | Primary source | SPDX | Commercial | Redistribution | Lane decision |
| --- | --- | --- | --- | --- | --- |
| CMU ARCTIC | https://www.festvox.org/cmu_arctic/ and the CMU ARCTIC license text mirrored in the dataset package | `LicenseRef-CMU-ARCTIC` | Yes | Yes (notice required) | `public-open` eligible |
| RAVDESS | https://zenodo.org/records/1188976 | `CC-BY-NC-SA-4.0` | No (commercial license is separate) | Attribution + share-alike + non-commercial | `public-extended` only |
| EmoV-DB | https://www.openslr.org/115/ and https://github.com/numediart/EmoV-DB/blob/master/LICENSE.md | custom non-commercial | No | Research-only | `public-extended` only |
| Thorsten-Voice 44 kHz | https://datacollective.mozillafoundation.org/datasets/cmm4de9w500ntmh073nx14k7p | `CC0-1.0` | Yes | Yes | `public-open` eligible |
| SpAA-LAB Vowels | https://zenodo.org/records/17611711 | `CC-BY-4.0` | Yes | Yes | `public-open` eligible |
| PTDB-TUG | https://www.spsc.tugraz.at/databases-and-tools/ptdb-tug-pitch-tracking-database-from-graz-university-of-technology.html — ODbL-1.0 (database) plus DbCL-1.0 (contents) per the project page | `ODbL-1.0` | Yes (ODbL §3.1: "These rights explicitly include commercial use, and do not exclude any field of endeavour.") | Attribution + share-alike on publicly redistributed derivative databases (ODbL §4.4) | **Gold-standard lane eligible.** Download-on-demand and per-entry expected_values tables do not trigger ODbL share-alike for v0.1; any future bulk redistribution of a derivative database must be released under ODbL or compatible. |
| PVQD | https://data.mendeley.com/datasets/9dz247gnyb/4 (Walden, St. John's University, Voice Foundation) | `CC-BY-4.0` | Yes | Yes (attribution required) | **Gold-standard lane eligible.** |
| Saarbrücken Voice Database (SVD) | Zenodo mirror https://zenodo.org/records/16874898 (maintained by Essen University Hospital; original at https://stimmdb.coli.uni-saarland.de) | `CC-BY-4.0` | Yes | Yes (attribution required) | **Gold-standard lane eligible** via the Zenodo mirror. The stimmdb.coli.uni-saarland.de UI is a browse interface; prefer the Zenodo archive for reproducible download. |
| Hillenbrand 1995 vowels | http://homepages.wmich.edu/~hillenbr/voweldata.html (TLS certificate currently broken; data also hosted with-permission at https://github.com/santiagobarreda/hillenbrand_et_al_1995) | **unresolved — no formal license on the primary site; third-party R packages (phonTools, soundgen) redistribute the data under their own GPL terms but that license belongs to the package, not the underlying data** | Unknown | Unknown | **Blocked from the default gold-standard lane for v0.1.** Two v0.2 paths: (a) obtain explicit written permission from James Hillenbrand covering redistribution of the audio and table data, or (b) swap in **SpAA-LAB Vowels** or another CC-BY-licensed vowel corpus as the formant anchor. |

## What this means for v0.1

- The pitch anchor for gold-standard lanes is **PTDB-TUG** (ODbL-1.0), wired in
  via download-on-demand rather than archive redistribution.
- The voice-quality cross-check corpus is **PVQD** (CC-BY-4.0), with **SVD**
  (CC-BY-4.0) available as an extended-severity companion.
- The formant anchor is **deferred** until either Hillenbrand permission is
  obtained or a CC-BY alternative (SpAA-LAB Vowels or similar) is evaluated
  for coverage of the canonical English vowel set.

The manifest metadata in `benchmarks/manifest_public.py` and
`benchmarks/manifest_sustained_vowel.py` is the executable source for current
suite lane classification. This document is the human audit trail for why
those fields are set that way.

## References

- ODbL 1.0 — https://opendatacommons.org/licenses/odbl/1-0/
- DbCL 1.0 — https://opendatacommons.org/licenses/dbcl/1-0/
- CC-BY 4.0 — https://creativecommons.org/licenses/by/4.0/
- PVQD publication — Walden, P. R. (2022). Perceptual Voice Qualities Database (PVQD): Database Characteristics. _Journal of Voice_, 36(6), 875.e15–875.e23. https://doi.org/10.1016/j.jvoice.2020.09.004
- PTDB-TUG publication — Pirker, G., Wohlmayr, M., Petrik, S., & Pernkopf, F. (2011). A Pitch Tracking Corpus with Evaluation on Multipitch Tracking Scenario. _Interspeech 2011_.
- Hillenbrand publication — Hillenbrand, J., Getty, L. A., Clark, M. J., & Wheeler, K. (1995). Acoustic characteristics of American English vowels. _The Journal of the Acoustical Society of America_, 97(5), 3099–3111.
