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
