# Live pitch in simulated rooms

`uv run python -m benchmarks.live_pitch_rooms.run --half tune` replays takes with known
pitch through simulated rooms and microphones into the live analyzer, in 20 ms packets at
48 kHz. It needs no downloads.

## Rules fixed before any change was tried

The takes come in two halves that share no voice, phrase or recording. Changes are tried on
`tune`. `check` is opened once, for the one change that did best on `tune`.

A change is better only if all of these hold on `check`:

1. It fixes what it was made for. For wrong numbers, octave and other large errors together
   fall by at least half, averaged over the fan, traffic and music rooms at 10 dB and
   5 dB. For missing pitch, the missed share in the affected room falls by at least half.
2. No room gains more than 0.1 points of octave or other large errors.
3. Low voices keep their notes. Below 120 Hz, no room gains more than 0.1 points of large
   errors or 0.5 points of missed pitch.
4. Silence stays silent. No room gains more than 0.5 points of false pitch.
5. It is no slower. In no room does the median delay after a voice starts or stops grow by
   more than 5 ms, or the 90th percentile by more than 20 ms. The median packet costs at
   most 10% more time.
6. The existing live pitch and noise gate tests pass unchanged.

## Result: judging harmonics against the gaps between them

Before the change, noise in the gaps between harmonics passed for the harmonics of a voice an
octave or more lower. Voices from 150 to 500 Hz were shown at half or a third of their pitch,
often for a whole phrase. Voices below 110 Hz were not.

The live analyzer now takes 1.5 times the level between harmonics off each harmonic before the
subharmonic penalty, and applies that penalty at a third of the pitch too. Saved analysis is
unchanged. On `check`, before → after, in percent of frames:

| Room | More than 20% wrong | Missed | Wrong below 120 Hz | False pitch |
| --- | --- | --- | --- | --- |
| quiet room | 0.0 → 0.0 | 1.8 → 1.8 | 0.0 → 0.0 | 1.1 → 1.1 |
| fan, 20 dB | 0.2 → 0.0 | 2.3 → 2.3 | 0.0 → 0.0 | 0.1 → 0.1 |
| fan, 10 dB | 10.9 → 0.5 | 6.8 → 6.9 | 0.0 → 0.0 | 0.0 → 0.0 |
| fan, 5 dB | 40.2 → 9.4 | 8.7 → 9.4 | 0.0 → 0.0 | 0.2 → 0.2 |
| traffic, 20 dB | 0.0 → 0.0 | 2.0 → 2.0 | 0.0 → 0.0 | 0.4 → 0.4 |
| traffic, 10 dB | 1.3 → 0.0 | 3.9 → 4.0 | 0.0 → 0.0 | 0.1 → 0.1 |
| traffic, 5 dB | 7.1 → 0.6 | 6.9 → 7.1 | 0.0 → 0.0 | 0.0 → 0.0 |
| music, 20 dB | 0.3 → 0.1 | 2.2 → 2.2 | 0.0 → 0.0 | 0.6 → 0.6 |
| music, 10 dB | 15.1 → 7.6 | 5.8 → 5.8 | 0.0 → 0.0 | 0.3 → 0.3 |
| second talker, 20 dB | 0.8 → 0.5 | 2.0 → 2.0 | 0.1 → 0.1 | 35.5 → 35.5 |
| second talker, 10 dB | 6.2 → 4.7 | 3.5 → 3.6 | 0.5 → 0.5 | 45.6 → 45.6 |
| echo, small room | 0.0 → 0.0 | 1.8 → 1.8 | 0.1 → 0.1 | 1.4 → 1.4 |
| echo, tiled room | 0.1 → 0.1 | 2.5 → 2.5 | 0.1 → 0.1 | 8.3 → 8.3 |
| Bluetooth narrow band | 1.3 → 1.3 | 2.0 → 2.0 | 3.8 → 3.9 | 1.0 → 1.0 |
| Bluetooth narrow band and fan, 20 dB | 1.3 → 1.3 | 3.0 → 3.1 | 3.9 → 4.0 | 0.4 → 0.4 |

Averaged over the five rooms of rule 1, wrong frames fell from 14.9% to 3.6% (17.5% to 4.9% on
`tune`). Rules 1 to 4, the delays in rule 5 and rule 6 hold on both halves. Packet cost was not
settled: the machine was shared, and the medians were 0.33 to 0.41 ms before and 0.39 to
0.40 ms after.

Raising the odd-harmonic limit from 0.15 to 0.35 as well did better on noise, but was dropped:
an existing test's 170 Hz voice with a dominant second harmonic was then shown at 340 Hz.

## What is still wrong

- With noise, a low voice whose every other harmonic, or two of every three, is about 20 dB
  weaker can now be shown at two or three times its pitch. In quiet it is not. No voice in
  this set has that shape.
- Loud music still pulls voices down. Under music 10 dB below the voice, 7.6% of frames are
  wrong.
- Someone else talking 20 dB below the learner is shown as the learner's pitch in the pauses.
- A soft voice (-40 dBFS) that is already speaking when the take starts is missing until its
  first pause, because the opening 50 ms count as the room.
- These voices are synthetic apart from three short clips. The effect on recorded speech with
  a laryngograph reference (PTDB-TUG, CMU ARCTIC) has not been measured.
