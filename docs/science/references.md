# References cited in the analysis code

Comments and docstrings in `src/vocal_analyzer`, `rust` and `benchmarks` name their sources by
author and year. This page gives the full record of each source below, with the files that cite it.
A source that the user guide also cites is on its [Sources](../user/en/sources.md) page only. Not yet
listed: Burg 1975, Childers 1978, Darwin 2005, Flanagan 1972, Sondhi and Schroeter 1987 and some of
the speech corpora that `benchmarks/` names.

## Voice quality

- Boersma P (1993). Accurate short-term analysis of the fundamental frequency and the harmonics-to-noise ratio of a sampled sound. *Proceedings of the Institute of Phonetic Sciences* (University of Amsterdam) 17, 97–110. [Praat manual record](https://www.fon.hum.uva.nl/praat/manual/Boersma__1993_.html)
  Cited in `rust/crates/vocal-core/src/hnr.rs`.
- Buckley DP, Abur D, Stepp CE (2023). Normative values of cepstral peak prominence measures in typical speakers by sex, speech stimuli, and software type across the life span. *American Journal of Speech-Language Pathology* 32(4), 1565–1577. [doi:10.1044/2023_AJSLP-22-00264](https://doi.org/10.1044/2023_AJSLP-22-00264)
  Cited in `rust/crates/vocal-core/src/cpps.rs` and `benchmarks/praat_cpps.py`.
- Fant G (1995). The LF-model revisited. Transformations and frequency domain analysis. *STL-QPSR* 36(2–3), 119–156. [KTH publication list](https://www.speech.kth.se/gunnarfant/publications.html)
  Cited in `benchmarks/tube/source.py`.
- Fant G, Liljencrants J, Lin Q (1985). A four-parameter model of glottal flow. *STL-QPSR* 26(4), 1–13. [KTH publication list](https://www.speech.kth.se/gunnarfant/publications.html)
  Cited in `benchmarks/tube/source.py`.
- Heman-Ackah YD, Michael DD, Baroody MM, Ostrowski R, Hillenbrand J, Heuer RJ, Horman M, Sataloff RT (2003). Cepstral peak prominence: a more reliable measure of dysphonia. *Annals of Otology, Rhinology & Laryngology* 112(4), 324–333. [doi:10.1177/000348940311200406](https://doi.org/10.1177/000348940311200406)
  Cited in `rust/crates/vocal-core/src/cpps.rs` and `benchmarks/praat_cpps.py`.
- Hillenbrand J, Houde RA (1996). Acoustic correlates of breathy vocal quality: dysphonic voices and continuous speech. *Journal of Speech and Hearing Research* 39(2), 311–321. [doi:10.1044/jshr.3902.311](https://doi.org/10.1044/jshr.3902.311)
  Cited in `rust/crates/vocal-core/src/cpps.rs` and `benchmarks/praat_cpps.py`.
- Horii Y (1980). Vocal shimmer in sustained phonation. *Journal of Speech and Hearing Research* 23(1), 202–209. [doi:10.1044/jshr.2301.202](https://doi.org/10.1044/jshr.2301.202)
  Cited in `rust/crates/vocal-core/src/perturbation.rs`.
- Klatt DH, Klatt LC (1990). Analysis, synthesis, and perception of voice quality variations among female and male talkers. *Journal of the Acoustical Society of America* 87(2), 820–857. [doi:10.1121/1.398894](https://doi.org/10.1121/1.398894)
  Cited in `models/ranges.py`.
- Teixeira JP, Oliveira C, Lopes C (2013). Vocal acoustic analysis – jitter, shimmer and HNR parameters. *Procedia Technology* 9, 1112–1122. [doi:10.1016/j.protcy.2013.12.124](https://doi.org/10.1016/j.protcy.2013.12.124)
  Cited in `rust/crates/vocal-core/src/perturbation.rs`.

## Pitch

- De Looze C, Hirst DJ (2008). Detecting changes in key and range for the automatic modelling and coding of intonation. *Proceedings of Speech Prosody 2008*, 135–138. [doi:10.21437/SpeechProsody.2008-32](https://doi.org/10.21437/SpeechProsody.2008-32)
  Cited in `engine/pitch.py`.
- Gelfer MP, Bennett QE (2013). Speaking fundamental frequency and vowel formant frequencies: effects on perception of gender. *Journal of Voice* 27(5), 556–566. [doi:10.1016/j.jvoice.2012.11.008](https://doi.org/10.1016/j.jvoice.2012.11.008)
  Cited in `models/ranges.py`.
- Holmberg EB, Oates J, Dacakis G, Grant C (2010). Phonetograms, aerodynamic measurements, self-evaluations, and auditory perceptual ratings of male-to-female transsexual voice. *Journal of Voice* 24(5), 511–522. [doi:10.1016/j.jvoice.2009.02.002](https://doi.org/10.1016/j.jvoice.2009.02.002)
  Cited in `models/ranges.py`.
- Leyns C, Papeleu T, Tomassen P, T'Sjoen G, D'haeseleer E (2021). Effects of speech therapy for transgender women: a systematic review. *International Journal of Transgender Health* 22(4), 360–380. [doi:10.1080/26895269.2021.1915224](https://doi.org/10.1080/26895269.2021.1915224)
  Cited in `models/ranges.py`.
- Leyns C, Adriaansen A, Daelman J, Bostyn L, Meerschman I, T'Sjoen G, D'haeseleer E (2024). Long-term acoustic effects of gender-affirming voice training in transgender women. *Journal of Voice* 40(5), 1525.e1–1525.e15. Published online May 2024; the issue is dated 2026. [doi:10.1016/j.jvoice.2024.04.007](https://doi.org/10.1016/j.jvoice.2024.04.007)
  Cited in `models/results.py`.

## Recording quality

- Martin R (2001). Noise power spectral density estimation based on optimal smoothing and minimum statistics. *IEEE Transactions on Speech and Audio Processing* 9(5), 504–512. [doi:10.1109/89.928915](https://doi.org/10.1109/89.928915)
  Cited in `engine/quality.py`.

## Vowels and resonance

- Fitch WT (1997). Vocal tract length and formant frequency dispersion correlate with body size in rhesus macaques. *Journal of the Acoustical Society of America* 102(2), 1213–1222. [doi:10.1121/1.421048](https://doi.org/10.1121/1.421048)
  Cited in `engine/formants.py`.
- Hillenbrand J, Getty LA, Clark MJ, Wheeler K (1995). Acoustic characteristics of American English vowels. *Journal of the Acoustical Society of America* 97(5), 3099–3111. [doi:10.1121/1.411872](https://doi.org/10.1121/1.411872)
  Cited in `engine/vowel_labels.py`, `engine/vowel_segments.py`, `models/ranges.py` and `synthesis/sketch.py`.
- Peterson GE, Barney HL (1952). Control methods used in a study of the vowels. *Journal of the Acoustical Society of America* 24(2), 175–184. [doi:10.1121/1.1906875](https://doi.org/10.1121/1.1906875)
  Cited in `engine/vowel_segments.py`.
- Reby D, McComb K (2003). Anatomical constraints generate honesty: acoustic cues to age and weight in the roars of red deer stags. *Animal Behaviour* 65(3), 519–530. [doi:10.1006/anbe.2003.2078](https://doi.org/10.1006/anbe.2003.2078)
  Cited in `engine/formants.py` and `models/ranges.py`.

## Sibilants

- Forrest K, Weismer G, Milenkovic P, Dougall RN (1988). Statistical analysis of word-initial voiceless obstruents: preliminary data. *Journal of the Acoustical Society of America* 84(1), 115–123. [doi:10.1121/1.396977](https://doi.org/10.1121/1.396977)
  Cited in `benchmarks/sibilants.py`.
- Jongman A, Wayland R, Wong S (2000). Acoustic characteristics of English fricatives. *Journal of the Acoustical Society of America* 108(3), 1252–1263. [doi:10.1121/1.1288413](https://doi.org/10.1121/1.1288413)
  Cited in `benchmarks/sibilants.py`.

## Recordings and alignments

- Bittner R, Pasalo K, Bosch JJ, Meseguer Brocal G, Rubinstein D (2021). vocadito: a dataset of solo vocals with f0, note, and lyric annotations, version 3. *Zenodo*. [doi:10.5281/zenodo.5578807](https://doi.org/10.5281/zenodo.5578807)
  Cited in `benchmarks/manifest_vocadito.py` and `benchmarks/validation/vocadito.py`.
- Lugosch L (2019). LibriSpeech Alignments, version 1.0. *Zenodo*. [doi:10.5281/zenodo.2619474](https://doi.org/10.5281/zenodo.2619474)
  Cited in `benchmarks/phone_aligner/corpus.py`.
- Munson B, Dolquist DV (2025). The perception of (trans)masculinity in speech: effects of acoustic characteristics and rater identity. *Journal of Speech, Language, and Hearing Research* 68(8), 3798–3822. [doi:10.1044/2025_JSLHR-24-00756](https://doi.org/10.1044/2025_JSLHR-24-00756)
  Cited in `benchmarks/manifest_munson_dolquist.py` and `benchmarks/validation/munson_dolquist.py`.
