# A second opinion on every number

This experiment measures every number the app shows with other tools and compares the answers.
It changes nothing in the app.

## Method

- **App:** the shipped analysis, called through `app_numbers.py`.
- **Praat:** the matching command through `parselmouth`, at the settings named in each table.
- **Second tool:** librosa, openSMILE, or the published formula written directly in numpy.
- **Known value:** `voices.py` builds voices from chosen pitch, formants, bandwidths, source
  tilt, noise and pulse timing. The truth follows from those choices and never from an
  analysis tool. A second synthesizer and Praat's KlattGrid confirmed the voices.
- **Real speech:** the public clip in `spikes/fixtures`, as WAV and two MP3 files. It has no
  known values, so it shows agreement only.

Neither tool is right by default. The known value decides. Each disagreement was then attacked
by a second reviewer with separate scripts, and the text states only what survived.

## Tables

[RESULTS.md](RESULTS.md) lists every number with its result. The details are in
[pitch](tables-pitch.md), [resonance](tables-resonance.md), [voice quality](tables-quality.md),
[spectrum and sibilants](tables-spectrum.md), and
[live readings and recording checks](tables-live.md).

## Disagreements that matter most

1. **Hum in pauses can become the pitch.** Four 200 Hz vowels with a 120 Hz hum 40 dB down in
   the pauses read 120 Hz and 98% voiced. Praat reads 200 Hz and 38%.
2. **A less-used register disappears.** Speech at 110 Hz with a fifth of it at 260 Hz shows a
   high pitch (P95) of 110 Hz. The second pitch pass searches too narrow a range.
3. **Voice Quality (H1\*-A3\*) follows intonation.** Pitch that moves half a semitone each way
   raises it by about 14 dB with the same voice. In ordinary readings the effect is near 3 dB.
4. **Live resonance is often wrong on clear held vowels.** With realistic bandwidths it was more
   than 10% off in a third to 60% of cases. The design notes already name the cause.
5. **A held, low-voiced "oo" in light noise can read 1.3 to 1.9 times too bright.** This did not
   happen inside phrases. "Ee" at 350 Hz read 16% too high.
6. **Two recording warnings can be false.** Speech without quiet pauses is called noisy, and some
   vowels in white noise are said to lack high frequencies.

## Limits

- One real speaker in the tables. Nobody changed their own voice on purpose.
- Synthetic vowels are more regular than speech, and their noise is white unless stated.
- How often home recordings hold the hum of result 1 was not measured.
- The proposed fixes were tried in Python only. No Rust change was built.

## Sources

- Formant bandwidths of real voices:
  [Hanna, Smith and Wolfe (2016)](https://doi.org/10.1121/1.4948754).
- Centers of /s/ and /sh/ for men and women:
  [Haley and others (2010)](https://doi.org/10.1016/j.wocn.2010.07.006).
- Correction of harmonic levels: Iseli, Shue and Alwan (2007).

## Run it

The reference libraries are not part of the normal setup. Install `librosa` and `opensmile`
beside the app, then run from the repository root:

```sh
python benchmarks/experiments/second-opinion/run.py
```

It takes about one minute on four cores and rewrites the tables.
