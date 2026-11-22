# Reed Gender and Language benchmark

`make bench-reed-gender` runs the opt-in research-local study and prints Markdown
tables. It caches 2,516,346,640 bytes of WAVs in `benchmarks/.cache/corpus/reed-gender/`. An
empty cache is sufficient. The benchmark uses public files from release 1.1
under CC-BY-NC-SA-4.0. Public downloads require no login, payment, agreement
or access request. The adapter downloads individual files and leaves
participant-restricted files out. Audio, source tables and per-frame tracks
stay local. [Dataset and license](https://doi.org/10.7910/DVN/M1EKER).

The adapter checks the SHA-256 of the original demographics CSV and a second
SHA-256 over the eligible public WAV inventory sorted by name. The inventory
pin covers each WAV's name, Dataverse file ID, size and repository MD5. Each
transfer stops once it exceeds its listed byte count, and its MD5 must match
before the file moves into the cache.
The selected WAVs must fit within 12 GB.

## Cohort

The groups contain nine nonbinary speakers, nine women and nine men, using the
reported gender identity. All nine nonbinary speakers qualify. The comparison
groups match on the word list, performed story, Rainbow Passage and a public
single-file EGG capture. A fixed hash of the participant code orders eligible
women and men before selection. The dataset description reports 69
participants aged 18 to 30. The demographics CSV has 68 rows with birth years
from 1933 to 1995, and only the 1933 row falls outside 1980 to 1995. Age is
therefore outside the matching criteria. Sex assigned at birth and the
affective perception data are unused.

## Scoring

- The EGG WAV stays intact. For each word list and story, match six 4 s
  high-band energy patterns from the primary microphone against both native
  channels. Require at least three matches with correlation of at least 0.45
  and offsets within 0.20 s. Among channels that pass this screen, the
  winner must lead by at least 0.10 in correlation averaged over all six
  anchors, with absent matches contributing zero. The local coverage table
  shows each selected speaker and either coverage or the reason a task could
  not be scored. The Rainbow Passage precedes EGG attachment in the protocol.
- Run the shipped tracker once over the whole microphone channel of the EGG
  capture, after the shipped 16 kHz preprocessing, so its adaptive pitch
  range comes from the whole recording as in the application. Run the shared
  dEGG and Praat agreement helper once over the whole EGG channel at native
  rate on a 10 ms grid, so its clipping threshold and polarity also come
  from the whole capture. Mask estimator disagreement and frames within
  60 ms of a clipped EGG sample.
- Report two frame selections from those tracks. The task span runs from
  the start of the first matched anchor to the end of the last one; it
  measures the tool over continuous task speech, pauses included. When the first and
  last anchors match, it leaves out about the first 10% and the last 15% of
  the task. The matched windows
  keep only the 4 s anchors themselves; they favor stretches whose high-band
  energy matched, which may leave out quiet and phrase-final speech. Coverage
  is the selection's scored duration divided by the primary task duration.
  Exclude pitch tasks with fewer than 2% reference-voiced frames in the span.
  Pool V/UV agreement over unmasked frames, missing estimates over
  reference-voiced frames, and octave and gross errors over mutually voiced
  frames. Octave and gross error rates are unavailable with zero mutually
  voiced frames. Gross errors exceed 20% relative F0 error.
- Flag EGG creak candidates from irregular closure periods. An 80 ms window
  needs at least four periods of 2–40 ms and at least two consecutive-period
  ratios of 1.3 or more. Exclude clipped windows before keeping runs of
  at least four 10 ms frames. Report the share masked and score dropped estimates,
  estimates within 0.45–0.55 times EGG F0 and estimates within 20% of EGG F0
  over the agreed voiced frames. This proxy covers irregular creak and can
  include closure detection errors. It has no human-label validation.
- Report whole-recording and acoustic per-vowel formants from the primary
  microphone for all three tasks using the benchmark's corridor-off
  settings. Whole-recording formants remain the continuity baseline. Report
  per-vowel coverage and within-recording differences between mode
  aggregates. The release supplies no instrumental formant reference.

## Measurements

One cache-only run of `make bench-reed-gender` (20 min wall on a shared
6-core host, environment setup included) scored 48 of 54 EGG tasks: 7 nonbinary speakers, 9 women and 8 men.
Matched alignments had a median anchor correlation of at least 0.80, a
channel margin of at least 0.15 and an anchor offset spread of at most
0.04 s. The task span covered 33.78% to 77.17% of each primary task; the
matched windows covered 10.44% to 51.68%.

Octave error is the share of mutually voiced frames whose estimate is off
by a factor of 1.8 to 2.2 or 0.45 to 0.55; it counts only frames where both the EGG reference and
the analyzer report voicing, so a tracker that drops hard frames scores
lower here and higher on missing. Missing is the share of reference-voiced
frames with no estimate. Both pool frames across speakers, so a speaker
with more voiced frames weighs more.

### Task span (first to last matched anchor)

| Group | Speakers | Tasks | Mutually voiced frames | V/UV agreement | Missing | Octave error | Gross error |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Nonbinary | 7 | 14 | 43,221 | 94.06% | 12.28% | 0.55% | 0.79% |
| Women | 9 | 18 | 49,771 | 94.47% | 10.26% | 2.66% | 3.29% |
| Men | 8 | 16 | 36,201 | 86.28% | 28.85% | 0.83% | 1.30% |

### Matched 4 s anchor windows

| Group | Speakers | Tasks | Mutually voiced frames | V/UV agreement | Missing | Octave error | Gross error |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Nonbinary | 7 | 14 | 10,388 | 94.63% | 12.52% | 0.13% | 0.24% |
| Women | 9 | 18 | 11,681 | 95.45% | 9.98% | 1.21% | 1.81% |
| Men | 8 | 16 | 8,909 | 86.98% | 28.15% | 0.12% | 0.85% |

The windows give lower octave error than the span in every group, about a
quarter of the span figure for nonbinary speakers, a seventh for men and under half for
women. Missing rates differ by less than one percentage point between the two
selections. The span is the closer measure of the tool on continuous task
speech; the windows are the stretches the alignment check could confirm.

### Spread across speakers, task span

Each speaker's frames are pooled over their scored tasks; the table gives
the median and the range of those per-speaker rates.

| Group | Speakers | Missing median | Missing range | Octave error median | Octave error range |
| --- | ---: | ---: | ---: | ---: | ---: |
| Nonbinary | 7 | 10.85% | 2.95% to 20.57% | 0.32% | 0.07% to 1.40% |
| Women | 9 | 9.48% | 6.90% to 19.77% | 2.19% | 0.00% to 5.47% |
| Men | 8 | 25.29% | 12.65% to 64.84% | 0.45% | 0.00% to 4.03% |

With the matched windows the medians are 11.24%, 8.98% and 27.17% missing
and 0.07%, 1.14% and 0.00% octave error (nonbinary, women, men). Men's
pooled missing rate sits above their median because one speaker misses
64.84% of reference-voiced frames. Women's octave error is spread across
speakers, with a median of 2.19%.

### Tasks that could not be scored

Six tasks from three speakers, two nonbinary and one man, failed alignment
on both the word list and the story ("No consistent alignment"). The
figures below come from a separate one-off run of the same alignment code
that printed each capture's length, channel level and anchor matches. Capture
length does not explain it: their EGG captures run 232.1 s to 317.9 s,
inside the range of scored captures. The man's EGG capture is near-silent
on both channels (RMS -84.1 dBFS against -45.4 dBFS or louder elsewhere),
and no anchor correlates above 0.19. The two nonbinary speakers' captures
carry signal at ordinary levels, and single anchors match with
correlation up to 0.79, but the matched offsets disagree: in the closest
case four anchors fall between 104.7 s and 106.3 s, and elsewhere they
scatter over minutes. The primary task recording does not map onto the
EGG capture with one time offset, which fits an edited or separately
recorded primary file; the data cannot say which. Losing two of nine
nonbinary speakers leaves the nonbinary figures on seven.

### Creak candidates and formants

Over the task span the reference masked 71.34% of 21,396 EGG creak
candidate frames. Of 5,626 candidate frames with agreed voiced F0, the
analyzer dropped 37.82% and halved 1.83%. Over the matched windows the
corresponding figures are 71.49% of 4,605 frames masked, and 36.27% dropped
and 0.41% halved of 1,213. Both formant modes returned results for all 81
primary recordings.
