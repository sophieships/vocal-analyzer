# References cited in the analysis code

Comments and docstrings in `src/vocal_analyzer` name their sources by author and year.
Most of those sources are on the user guide's [Sources](../user/en/sources.md) page,
which gives each one with the finding the guide relies on. This page lists the rest, so
that every author and year citation in the analysis code resolves to a full record. Each
entry gives the record and the files that cite it.

## Voice quality

- Heman-Ackah YD, Michael DD, Baroody MM, Ostrowski R, Hillenbrand J, Heuer RJ, Horman M, Sataloff RT (2003). Cepstral peak prominence: a more reliable measure of dysphonia. *Annals of Otology, Rhinology & Laryngology* 112(4), 324–333. [doi:10.1177/000348940311200406](https://doi.org/10.1177/000348940311200406)
  Cited in `engine/voice_quality.py`.
- Buckley DP, Abur D, Stepp CE (2023). Normative values of cepstral peak prominence measures in typical speakers by sex, speech stimuli, and software type across the life span. *American Journal of Speech-Language Pathology* 32(4), 1565–1577. [doi:10.1044/2023_AJSLP-22-00264](https://doi.org/10.1044/2023_AJSLP-22-00264)
  Cited in `engine/voice_quality.py`.
- Klatt DH, Klatt LC (1990). Analysis, synthesis, and perception of voice quality variations among female and male talkers. *Journal of the Acoustical Society of America* 87(2), 820–857. [doi:10.1121/1.398894](https://doi.org/10.1121/1.398894)
  Cited in `models/ranges.py`.
- Simpson AP (2012). The first and second harmonics should not be used to measure breathiness in male and female voices. *Journal of Phonetics* 40(3), 477–490. [doi:10.1016/j.wocn.2012.02.001](https://doi.org/10.1016/j.wocn.2012.02.001)
  Cited in `engine/voice_quality.py`.

## Pitch

- Leyns C, Adriaansen A, Daelman J, Bostyn L, Meerschman I, T'Sjoen G, D'haeseleer E (2024). Long-term acoustic effects of gender-affirming voice training in transgender women. *Journal of Voice* 40(5), 1525.e1–1525.e15. Published online May 2024; the issue is dated 2026. [doi:10.1016/j.jvoice.2024.04.007](https://doi.org/10.1016/j.jvoice.2024.04.007)
  Cited in `engine/pitch.py`, `models/results.py` and `summaries/interpreter.py`.

## Recording quality

- Martin R (2001). Noise power spectral density estimation based on optimal smoothing and minimum statistics. *IEEE Transactions on Speech and Audio Processing* 9(5), 504–512. [doi:10.1109/89.928915](https://doi.org/10.1109/89.928915)
  Cited in `engine/quality.py`.

## Vowels and resonance

- Peterson GE, Barney HL (1952). Control methods used in a study of the vowels. *Journal of the Acoustical Society of America* 24(2), 175–184. [doi:10.1121/1.1906875](https://doi.org/10.1121/1.1906875)
  Cited in `engine/vowel_segments.py`.
- Pisanski K, Rendall D (2011). The prioritization of voice fundamental frequency or formants in listeners' assessments of speaker size, masculinity, and attractiveness. *Journal of the Acoustical Society of America* 129(4), 2201–2212. [doi:10.1121/1.3552866](https://doi.org/10.1121/1.3552866)
  Cited in `models/ranges.py`.

## Sibilants

- Forrest K, Weismer G, Milenkovic P, Dougall RN (1988). Statistical analysis of word-initial voiceless obstruents: preliminary data. *Journal of the Acoustical Society of America* 84(1), 115–123. [doi:10.1121/1.396977](https://doi.org/10.1121/1.396977)
  Cited in `engine/sibilants.py`.
- Jongman A, Wayland R, Wong S (2000). Acoustic characteristics of English fricatives. *Journal of the Acoustical Society of America* 108(3), 1252–1263. [doi:10.1121/1.1288413](https://doi.org/10.1121/1.1288413)
  Cited in `engine/sibilants.py`.
