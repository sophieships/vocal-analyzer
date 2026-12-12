# L2-ARCTIC sibilant diagnostics

L2-ARCTIC v5.0 provides external phone intervals for estimating /s, z/ detector coverage
and measuring spectral moments on matched windows. The release contains 3,599 corrected
sentences from 24 speakers across six first languages. The diagnostic reports /ʃ/ separately.
[L2-ARCTIC corpus](https://psi.engr.tamu.edu/l2-arctic-corpus/)

The product's phone-gated measurement uses /s, z/ and computes power-weighted moments
from 25 ms Hamming windows over 1–8 kHz on 16 kHz audio. The benchmark applies those
frame and frequency settings to the corrected windows at the analysis rate. The native
side uses the same windows on the 44.1 kHz source and measures from 0 Hz to Nyquist.
The difference reflects both resampling and the frequency limits.

## Reproduce the report

Obtain the CC BY-NC 4.0 release through the corpus site and extract the speaker archives
into one directory. Each speaker directory needs its `annotation/` TextGrids and the
matching `wav/` files. Use the corrected read-speech subset, with realized labels for
substitutions and insertions. [Annotation documentation](https://psi.engr.tamu.edu/l2-arctic-corpus-docs/)

```sh
make sync
make bench-l2-arctic-sibilants L2_ARCTIC_DIR=path/to/corpus L2_ARCTIC_OUT=path/to/report
```

`report.md` gives overall, corpus sex label, and first-language tables. `report.json`
also keeps speaker and utterance IDs, reference counts, and each paired token's time
interval and moments in order of center of gravity, spread, skewness, and kurtosis.
The benchmark reads the corpus directly without populating a cache.

## How to read the tables

- Each 10 ms hop contributes a coverage observation when its frame center falls in a
  corrected phone interval. Silence, deletions, and unknown realizations are excluded.
  Precision is the share of accepted ungated detector frames on /s, z/. Recall is the
  share of /s, z/ reference frames the detector accepts. The report groups /ʒ/ and the
  affricates /tʃ, dʒ/ as other sibilants, separate from /ʃ/ and non-sibilants.
- Missing output counts all corrected utterances for which the product's phone-gated
  path returns no /s, z/ result, including utterances with no annotated /s, z/.
- The moment tables use every paired window contained within its corrected phone
  interval. Short tokens and frames that cannot be measured in both bands contribute
  no pair. Each phone token contributes its median frame moments, each speaker
  contributes their mean across tokens, and the table averages speakers equally.
  The 95% percentile interval resamples paired speaker differences. Groups with one
  contributing speaker show a point estimate alone.

## Measured results

The ungated detector had 79.7% frame precision and 42.5% frame recall for /s, z/
across all 24 speakers. It accepted 3,502 of 19,847 annotated /ʃ/ frames (17.6%) and
5,444 of 1,005,302 non-sibilant frames (0.54%). The phone-gated product path had no
/s, z/ result in 753 of 3,599 utterances (20.9%).

The paired center-of-gravity differences below use native full-band minus 16 kHz.
The generated report includes spread, skewness, kurtosis, and the first-language
breakdowns.

| Corpus sex label | Phone | Speakers | Paired tokens | 16 kHz (Hz) | Native (Hz) | Difference (Hz) | 95% interval (Hz) |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |
| All | /s/ | 24 | 6,546 | 5,838 | 5,652 | −186 | [−506, +125] |
| All | /z/ | 24 | 2,161 | 5,575 | 3,645 | −1,930 | [−2,428, −1,484] |
| All | /ʃ/ diagnostic | 24 | 1,403 | 4,183 | 3,843 | −340 | [−484, −211] |
| Female | /s/ | 12 | 3,338 | 6,147 | 6,183 | +37 | [−393, +468] |
| Female | /z/ | 12 | 1,046 | 5,949 | 4,372 | −1,577 | [−2,249, −871] |
| Female | /ʃ/ diagnostic | 12 | 699 | 4,369 | 4,098 | −272 | [−427, −89] |
| Male | /s/ | 12 | 3,208 | 5,529 | 5,121 | −409 | [−877, −15] |
| Male | /z/ | 12 | 1,115 | 5,201 | 2,919 | −2,282 | [−2,879, −1,696] |
| Male | /ʃ/ diagnostic | 12 | 704 | 3,996 | 3,588 | −408 | [−637, −224] |

The run used v5.0 speaker archives from a pinned mirror. It verified each archive's
SHA-256 against the mirror metadata and checked the sample WAV and TextGrid against the
copies on the corpus site. [Pinned release mirror](https://huggingface.co/datasets/chikingsley/l2-arctic-release-v5.0/tree/cc02fd37197966e5de11ad737f7affd577c61992)

Zhao et al., *L2-ARCTIC: A Non-native English Speech Corpus*,
Interspeech 2018, [doi:10.21437/Interspeech.2018-1110](https://doi.org/10.21437/Interspeech.2018-1110).
