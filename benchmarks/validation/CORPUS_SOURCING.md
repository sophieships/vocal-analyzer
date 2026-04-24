# Corpus Sourcing

This file records the source and lane decision for corpora used or considered
by the benchmark validation roadmap. A corpus is eligible for a default
`public-open` or `gold-standard` lane only when the primary source clearly
permits commercial use and redistribution.

| Corpus | Primary source | License decision | v1.0 default lane |
| --- | --- | --- | --- |
| CMU ARCTIC | https://www.festvox.org/cmu_arctic/ and the CMU ARCTIC license text mirrored in the dataset package | Custom CMU ARCTIC license, commercial use and redistribution permitted with notice conditions | `public-open` eligible |
| RAVDESS | https://zenodo.org/records/1188976 | CC BY-NC-SA 4.0; commercial licenses are separate | `public-extended` only |
| EmoV-DB | https://www.openslr.org/115/ and https://github.com/numediart/EmoV-DB/blob/master/LICENSE.md | Custom non-commercial terms | `public-extended` only |
| Thorsten-Voice 44 kHz | https://datacollective.mozillafoundation.org/datasets/cmm4de9w500ntmh073nx14k7p | CC0-1.0 | `public-open` eligible |
| SpAA-LAB Vowels | https://zenodo.org/records/17611711 | CC BY 4.0 | `public-open` eligible |
| PTDB-TUG | https://www.spsc.tugraz.at/databases-and-tools/ptdb-tug-pitch-tracking-database-from-graz-university-of-technology.html | Unresolved for v1.0 until primary-source terms are captured alongside the archive | blocked from default gold-standard lane |
| Hillenbrand vowels | primary raw-audio and measurement source still to be pinned | Unresolved until raw audio and measurement terms are separated from derived package tables | blocked from default gold-standard lane |
| PVQD | primary source still to be pinned | Unresolved until the exact audio/reference release and terms are captured | blocked from default gold-standard lane |
| Saarbrucken Voice Database | primary access terms still to be pinned | Unresolved; likely extended/manual lane unless terms permit redistribution | blocked from default gold-standard lane |

The manifest metadata in `benchmarks/manifest_public.py` and
`benchmarks/manifest_sustained_vowel.py` is the executable source for current
suite lane classification. This document is the human audit trail for why those
fields are set that way.
