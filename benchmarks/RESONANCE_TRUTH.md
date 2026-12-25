# Resonance readings on voices with a known tract

`make bench-resonance-truth` changes one thing about a voice at a time and records what every
resonance reading does. Some changes alter the vocal tract by a known amount. The others leave
it alone, so a reading of the tract should not move. The run takes under five minutes on four
cores. Set `VOCAL_ANALYZER_DATA_DIR` and `VOCAL_ANALYZER_CONFIG_DIR` to temporary directories
first. Output goes to `benchmarks/.artifacts/resonance-truth/`.

## Method

Three generators share no source, filter or vowel targets.

- **Tube**: `benchmarks/tube` filters a glottal source through 44 sections at 17.5 and 14.5 cm.
- **Klatt**: `klattwerk` drives five formant filters from published vowel tables.
- **Recording**: WORLD splits two public clips (one man, one woman) into pitch, envelope and
  noise, moves the envelope along the frequency axis and joins them again.

The tube moves its lips, larynx or tongue directly. The other two apply the ratio of resonances
that the tube model gives for that movement. Pitch, source tilt, breathiness, nasality, loudness,
equalization, noise, vowels and speaking rate each change alone. Tilt and breathiness are
matched by setting, so their size differs between generators.

Two controls scale speech without WORLD. Playing a clip faster scales every resonance exactly,
and pitch with it. Praat's formant shift keeps pitch.

A reading's **slope** is the share of a length change it shows, fitted over four steps of 5% and
10%. Other movements are divided by that slope and stated as the length change they imitate. An
unrelated change **fools** a reading when it imitates 5% of tract length in the median voice, or
10% in any voice. A pitch **holds** when at least four voices show a number, all but one show 0.5
to 1.5 of a 10% change, and the reading stays within 5% of its value at 150 Hz. These limits were
set before the first run. Afterward one rule changed: a withheld reading no longer counts as wrong.

## Result

**Run** — `python -m benchmarks.resonance_truth.run`, the command behind the make target, on
2026-12-25 (Linux x86_64, Python 3.11, 4 workers). Movements are 100 times the natural log of the
ratio, which is close to a percentage. The last table comes from the tube model alone.

### Summary

Withheld counts the length steps for which a reading showed no number.

| Reading | Slope | Right way | Withheld | Slope 0.7 to 1.3, every step right | Half of a change | Fooled by (of 15) | Length over unrelated | Pitches it holds at (Hz) |
|---|---|---|---|---|---|---|---|---|
| Whole-recording dispersion | 0.92 | 23/24 | 0 | no | n/a | 5 | 8.5 | 100, 200, 250, 300, 500 |
| F1-F3 spacing | 0.99 | 23/24 | 0 | no | n/a | 4 | 8.2 | 100, 150, 200, 250, 300, 400 |
| Live gauge | -0.24 | 13/24 | 0 | no | 2.5 s (1/6) | n/a | 0.4 | none |
| Narrow filter | 0.90 | 24/24 | 0 | yes | 2.0 s (6/6) | 4 | 9.1 | 100, 150, 200 |
| Scale, saved | 1.00 | 15/15 | 9 | yes | n/a | 3 | 12.7 | 100, 150, 200, 250, 300, 400, 500 |
| Scale, live | 0.94 | 23/23 | 1 | yes | 2.5 s (4/5) | 2 | 10.9 | 100, 150, 200, 250, 300, 400, 500 |
| Spectral center | 0.44 | 21/24 | 0 | no | n/a | 12 | 0.3 | n/a |
| Treble balance | 0.00 | 12/24 | 0 | no | n/a | n/a | 0.0 | n/a |
| Pitch | 0.01 | 15/24 | 0 | no | n/a | n/a | 1.0 | n/a |

### Same movement as a tract this much shorter (%): median, then worst voice

Square brackets hold the raw movement (100 x natural log, or dB for treble balance) of a
reading whose slope is below 0.25, because it has no length to compare with.

| Change | Whole-recording dispersion | F1-F3 spacing | Live gauge | Narrow filter | Scale, saved | Scale, live | Spectral center | Treble balance | Pitch |
|---|---|---|---|---|---|---|---|---|---|
| tract shorter by 10% | +11 (+12) | +10 (+12) | [-2, -23] | +11 (+12) | +10 (+12) n=4 | +10 (+13) | +12 (+26) | [+0, +6] | [+0, +0] |
| tract shorter by 5% | +5 (-11) | +5 (+6) | [-6, -19] | +5 (+6) | +5 (+7) n=4 | +5 (+6) | +3 (+15) | [+0, +1] | [+0, +0] |
| tract longer by 5% | -5 (-14) | -5 (-9) | [-4, -5] | -5 (-7) | -5 (-8) n=4 | -6 (-9) n=5 | -8 (-18) | [-0, -1] | [-0, +0] |
| tract longer by 10% | -10 (-13) | -10 (-13) | [-1, -14] | -10 (-13) | -10 (-10) n=3 | -10 (-14) | -10 (-23) | [+0, +1] | [-0, +0] |
| lips spread | +2 (+4) | +3 (+5) | [-11, -29] | +3 (+5) | +4 (+4) n=3 | +4 (+6) n=5 | +16 (+23) | [+1, +1] | [+0, +0] |
| lips rounded | +2 (-7) | -4 (-10) | [+1, +14] | -6 (-9) | -5 (-10) n=4 | -4 (-11) n=5 | -21 (-50) | [+1, -4] | [+0, +0] |
| larynx raised 1 cm | +7 (+7) | +5 (+6) | [-10, -21] | +6 (+6) | +6 (+7) n=4 | +6 (+8) | +6 (+45) | [+1, +3] | [+0, +0] |
| larynx lowered 1 cm | -6 (-7) | -4 (-6) | [-5, -10] | -4 (-5) | -6 (-8) n=4 | -6 (-8) | -19 (-33) | [-1, -3] | [-0, +0] |
| tongue forward | +0 (-7) | +1 (+10) | [+1, -6] | +3 (+11) | +0 (-2) n=4 | -2 (-4) n=5 | -1 (-6) | [-0, -2] | [+0, +0] |
| tongue back | -0 (-4) | -3 (-4) | [-5, -15] | -3 (-5) | +1 (+2) n=4 | +1 (+2) | -1 (+63) | [+0, +5] | [+0, +0] |
| softer source (steeper tilt) | +2 (+6) | +2 (+3) | [+0, -16] | +1 (+5) | -1 (-6) n=3 | -0 (-6) n=5 | -91 (-183) | [-5, -11] | [-0, -1] |
| pressed source (flatter tilt) | -0 (-11) | -1 (-4) | [-2, -24] | -0 (-1) | -0 (+2) n=4 | -0 (+2) n=4 | +54 (+137) | [+5, +7] | [+0, +1] |
| breathy | +0 (-7) | -1 (+4) | [-2, -4] | -1 (-5) | +0 (-3) n=3 | +1 (+4) n=5 | +69 (+164) | [+5, +16] | [-0, -1] |
| nasal | +3 (+15) | +5 (+14) | [+6, +14] | +6 (+8) | -5 (-8) n=2 | -2 (-8) | -93 (-169) | [-3, -11] | [-0, -1] |
| 20 dB quieter | +0 (-0) | +0 (+0) | [-1, -5] | -1 (-1) | +0 (+0) n=4 | +0 (-1) n=5 | +0 (-0) | [+0, +0] | [+0, +0] |
| treble +10 dB | -0 (-5) | +1 (+2) | [+3, +9] | +0 (+3) | -1 (-7) n=4 | -1 (-7) n=5 | +81 (+152) | [+8, +9] | [+0, +1] |
| treble -10 dB | +1 (+3) | -1 (-3) | [-8, -30] | -2 (-5) | +1 (+1) n=3 | +1 (+3) n=5 | -37 (-55) | [-7, -9] | [+0, -0] |
| small microphone | -1 (-3) | +1 (+2) | [+1, -11] | -0 (+3) | -1 (-6) n=4 | -0 (-5) | +65 (+143) | [+5, +7] | [+0, +1] |
| telephone band | -15 (-39) | -3 (-15) | [-24, -29] | -4 (-31) | -10 (-14) n=3 | -9 (-12) n=3 | +11 (+78) | [-1, -2] | [+0, +1] |
| noise, 20 dB SNR | +0 (+4) | +0 (+2) | [-0, +17] | -0 (-5) | -1 (-3) n=4 | -1 (-4) | +9 (+16) | [+1, +4] | [+0, +1] |
| noise, 10 dB SNR | -8 (-27) | -3 (-11) | [-0, -23] | -5 (-23) | +8 (+8) n=1 | +6 (+10) n=5 | +71 (+118) | [+6, +13] | [+0, +4] |
| front vowels or first half | -1 (-8) | +2 (+4) | [+0, -11] | -0 (+5) | +0 (+0) n=1 | -3 (-3) n=4 | +26 (+55) | [+3, +5] | [+0, +8] |
| back vowels or second half | +1 (+10) | -5 (-10) | [-1, -14] | -6 (-10) | +1 (+1) n=2 | +1 (+1) n=2 | -30 (-38) | [-3, -9] | [-0, -8] |
| 30% slower | -0 (-6) | -0 (-2) | [-1, -2] | -0 (-1) | +0 (+1) n=4 | +0 (-4) | -1 (-1) | [-0, -0] | [+0, -1] |
| 40% faster | -0 (-1) | -0 (-2) | [-1, -5] | +1 (+2) | -0 (-1) n=4 | +0 (-1) | -0 (+2) | [+0, +0] | [+0, +1] |

### By pitch

Share of a 10% shorter tract shown (median), voices within 0.5 to 1.5 of those with a
reading, and the unchanged voice's movement from 150 Hz (100 x natural log).

| Reading | 100 Hz | 150 Hz | 200 Hz | 250 Hz | 300 Hz | 400 Hz | 500 Hz |
|---|---|---|---|---|---|---|---|
| Whole-recording dispersion | 1.04, 5/6, -0 | 0.99, 4/6, +0 | 1.00, 5/6, -0 | 0.93, 5/6, +0 | 1.01, 5/6, +0 | 0.99, 4/6, -1 | 0.86, 5/6, -2 |
| F1-F3 spacing | 1.00, 5/6, +0 | 0.94, 5/6, +0 | 0.93, 5/6, -0 | 0.95, 5/6, +0 | 0.97, 5/6, -0 | 1.05, 5/6, -2 | 0.74, 4/6, -1 |
| Live gauge | -0.20, 2/6, -2 | -1.45, 1/6, +0 | -0.09, 2/6, -1 | -0.26, 1/6, +2 | 0.04, 2/6, -5 | 0.18, 0/6, -1 | 0.04, 2/6, +1 |
| Narrow filter | 0.87, 6/6, +0 | 0.97, 6/6, +0 | 0.92, 5/6, -0 | 0.92, 4/6, -1 | 0.78, 4/6, -1 | 0.59, 3/6, -5 | 0.04, 2/6, -9 |
| Scale, saved | 1.06, 4/4, +0 | 1.13, 4/4, +0 | 0.96, 4/4, +1 | 0.94, 3/4, +0 | 0.85, 3/4, +0 | 1.00, 4/4, -1 | 0.99, 3/4, -0 |
| Scale, live | 1.08, 5/5, +0 | 1.04, 6/6, +0 | 0.91, 6/6, +1 | 1.09, 6/6, +0 | 0.97, 5/5, -0 | 1.01, 5/5, +0 | 0.81, 6/6, +0 |

### Slope by voice

| Reading | tube, 17.5 cm | tube, 14.5 cm | klatt, low | klatt, high | recording, man | recording, woman |
|---|---|---|---|---|---|---|
| Whole-recording dispersion | 0.86 | 0.98 | 1.04 | 1.04 | 0.65 | 0.44 |
| F1-F3 spacing | 1.00 | 0.96 | 0.99 | 1.07 | 0.99 | 0.47 |
| Live gauge | 0.79 | -0.29 | -1.18 | 0.58 | -0.19 | -1.19 |
| Narrow filter | 0.87 | 0.92 | 1.10 | 0.93 | 0.88 | 0.61 |
| Scale, saved | 1.10 | 0.96 | n/a | n/a | 0.87 | 1.04 |
| Scale, live | 0.71 | 1.07 | 1.07 | 0.72 | 0.81 | 1.07 |
| Spectral center | 0.27 | 0.43 | 0.45 | 0.38 | 0.92 | 0.77 |
| Treble balance | -0.07 | -0.03 | 0.00 | -0.00 | 0.32 | 0.09 |
| Pitch | 0.01 | 0.01 | 0.02 | 0.01 | 0.00 | 0.01 |

### Speech without WORLD: slope and steps the right way

| Reading | played faster or slower, man | played faster or slower, woman | Praat formant shift, man | Praat formant shift, woman |
|---|---|---|---|---|
| Whole-recording dispersion | 0.79, 2/4 | 0.98, 4/4 | 0.85, 3/4 | 1.09, 4/4 |
| F1-F3 spacing | 0.82, 3/4 | 0.96, 4/4 | 1.07, 4/4 | 1.08, 4/4 |
| Live gauge | -0.18, 2/4 | -1.05, 0/4 | -0.40, 1/4 | -1.33, 0/4 |
| Narrow filter | 0.60, 4/4 | 0.47, 4/4 | 0.63, 3/4 | -0.09, 2/4 |
| Scale, saved | 0.78, 4/4 | 1.06, 4/4 | 0.74, 4/4 | 1.01, 4/4 |
| Scale, live | 0.75, 4/4 | 1.06, 4/4 | 0.67, 4/4 | 1.03, 4/4 |
| Spectral center | 1.00, 4/4 | 0.75, 4/4 | 0.81, 3/4 | 0.60, 3/4 |
| Treble balance | 0.33, 4/4 | 0.04, 3/4 | 0.30, 4/4 | 0.07, 4/4 |
| Pitch | 1.01, 4/4 | 1.00, 4/4 | -0.01, 2/4 | 0.01, 4/4 |

### What the true resonances did, 100 x natural log

| Change | F1-F4 spacing | F1-F3 spacing | Average spacing F1-F4 |
|---|---|---|---|
| lips spread | +2.1 | +4.8 | +4.4 |
| lips rounded | +1.4 | -2.9 | -11.0 |
| larynx raised 1 cm | +5.8 | +5.5 | +6.5 |
| larynx lowered 1 cm | -6.3 | -3.1 | -5.4 |
| tongue forward | -0.6 | +4.6 | +0.2 |
| tongue back | -0.7 | -2.7 | +1.2 |

## What each reading can support

| Reading | What the app can say | When it should show nothing |
|---|---|---|
| Whole-recording dispersion | It follows overall tract length between recordings of similar text. A change near 5% can read backward. It does not measure brightness, and it does not see lip rounding. | Telephone-band audio, or noise near 10 dB SNR |
| F1-F3 spacing | The same, with more dependence on vowels and nasality. Compare the same words. | The same, and above 400 Hz |
| Live gauge | Nothing about direction. It was right in 13 of 24 steps on these voices and 3 of 16 on the speech controls. | No tested pitch supports it |
| Narrow filter | It moved the right way on synthetic voices, at about half size on speech played faster or slower. It needs more work on speech before it replaces the gauge. | Above 200 Hz |
| Resonance scale | It follows overall tract length in connected speech and ignores pitch, treble and breathiness best of the five. | Held vowels (already withheld), telephone-band audio, or noise near 10 dB SNR |

## Where the methods disagree

- **The woman's recording** gives dispersion a slope of 0.44 and F1-F3 spacing 0.47 through WORLD,
  but 0.98 and 0.96 when the same clip is played faster or slower. The loss comes from the
  resynthesis, so the low slopes do not count against those readings.
- **The man's recording** played faster or slower moved dispersion the wrong way in 2 of 4 steps,
  and one 5% shorter tract read 11% longer. A single small change can read backward.
- **The narrow filter** has a slope near 1 on synthetic voices and 0.47 to 0.60 on speech played
  faster or slower. Under Praat's shift it moved the right way in 5 of 8 steps. Synthetic
  formants are cleaner than recorded ones, so its result here is a best case.
- **The live gauge** fails in all three methods and both controls. The shipped filter rejects
  poles narrower than 80 Hz and takes the next pole instead
  ([resonance-estimators.md](../docs/science/resonance-estimators.md), Live peak filter).
- **Lip rounding** lowers the four formants by 11% on average in the tube model, yet the spacing
  between them grows by 1.4%. Dispersion is fitted to that spacing, so it cannot show rounding.
  An average of each formant over its number minus one half would show it.
- **The scale** is withheld on most Klatt takes because five fixed filters give too little sound
  variety. Its saved result rests on the tube and the recordings.

## Limits

Six voices, two of them recordings, and one random seed. The worst case in a row is often one
voice. No row is a person changing their own tract, so this shows what a reading can detect and
not what a learner will see. Held vowels, day-to-day variation and real microphones are not covered.
