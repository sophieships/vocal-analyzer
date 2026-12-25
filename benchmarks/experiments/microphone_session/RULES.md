# Frozen rules for the microphone session

`rules.py` holds these rules as code. This is version 2. Version 1 was committed before the scorer
ran on any session. Version 2 followed one attack with simulated sessions, before any recording
of a person. Each of its changes makes a PASS harder: signed pitch steps, the loudness check, rule 7
for every control and the check that each fake has numbers. Another change needs a new version
number and a new recording.

## One number per reading

Each stream is replayed once, from its first sample to its last, through the live analyzer. The
value of a reading is the median of what the screen would have shown during the reading's last
three seconds of voiced time. It needs at least one second of shown numbers. The scale counts only
once the app stops saying that it is still settling.

| Meter | What it is |
| --- | --- |
| `gauge` | Practice's main resonance gauge, F1–F3 spacing with its three-second median |
| `narrow` | The same with the experimental narrow peak filter |
| `scale` | The live resonance scale |
| `treble`, `pitch`, `loudness`, `random` | Fakes that must not pass |

The shift of a pair is the changed reading against the plain one: a log ratio for Hz and scale,
a difference for decibels and the random number.

## Pairs that leave the session

A pair leaves for every meter when one of its readings is missing, has under four seconds of
voice, has speech less than 15 dB above the quietest moments around it, clips in more than 1% of
its samples, has no steady pitch or lost sound, or when one reading has under 60% of the other's
voiced time. Samples within 1% of the reading's own peak count as clipped.
A brightness pair also leaves when the blind listener did not hear the intended change.

## Verdict for one meter

The rules apply in this order. *Shift* is the median shift over the brightness pairs. The *size*
of a control is the median absolute shift over its pairs.

1. **CANNOT TELL** with fewer than 6 brightness pairs that have a number.
2. **FAIL** when a meter that gets nine of ten pairs right would do this badly at most 5% of the
   time: 5 or fewer right of 8, 4 of 7, 3 of 6.
3. **FAIL** when a control with at least 2 pairs has a size at or above the shift.
4. **CANNOT TELL** when a control has fewer than 2 pairs with a number.
5. **CANNOT TELL** when guessing would do this well more than 5% of the time. A pass needs 7 of 8,
   7 of 7 or 6 of 6.
6. **CANNOT TELL** when a control's size is over half the shift.
7. **CANNOT TELL** when any single control pair moved as much as the shift.
8. **PASS** otherwise.

## Verdict for the session

A PASS becomes CANNOT TELL when

- the pitch pairs raised pitch by under 2 semitones,
- pitch moved more in the brightness pairs than in the pitch pairs,
- loudness moved more in the brightness pairs than in every control,
- the listener heard the change in fewer than 2 weight or 2 breathiness pairs, or
- any fake passed, or had numbers for fewer than 6 brightness pairs.

A FAIL stays a FAIL. Verdicts are provisional until the listening step is done.
