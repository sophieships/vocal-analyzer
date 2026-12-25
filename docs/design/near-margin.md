# Near margin

Recordings, Progress, and Practice report where a value sits against its band in one of four
states: inside the band, at the edge of it, near it, or outside it. This page states the
rule for "near", the margin per metric, and where the numbers come from.

## The rule

A value inside the band, edges included, is **inside**. A value within the band-edge
tolerance of either edge, on either side, is **at the edge**
([band-edge-tolerance.md](band-edge-tolerance.md)). A value outside the band is **near**
when its distance to the nearer edge is at most the metric's margin, and **outside**
otherwise.

- Pitch and resonance bands are in Hz. Their margin is a number of semitones of the edge
  frequency, so the near zone runs from `low / 2^(m/12)` to `high * 2^(m/12)` and widens
  with the edge.
- Expressiveness (F0 SD) is already in semitones, so its margin is added:
  `low - m` to `high + m`.
- Where a tolerance `t` is published, the margin is never less than `2t` in the metric's
  own unit, so a value at the edge outside the band always reads near. With the current
  values the floor binds only for pitch edges below about 71 Hz.
- Margins are measured from the band edge. They are the same on both sides of the band,
  so a large overshoot is outside.

| Metric | Margin | Tolerance | Floor |
|---|---|---|---|
| Pitch (median F0) | 1.0 ST | 2 Hz | 4 Hz |
| Resonance (formant dispersion) | 0.5 ST | held | none until a tolerance is published |
| Expressiveness (F0 SD) | 0.5 ST, added | 0.2 ST | 0.4 ST |

The margins are `NEAR_MARGINS_ST` in `src/vocal_analyzer/summaries/presentation.py`.
Reports, `GET /api/v1/targets`, the session list and the browser catalog serve them as
`near_margins`, keyed like `targets`. The browser classifies through one function,
`bandStatus` in `web/app/band-status.ts`, and words the result through `bandStatusText`.

## Near zones on the default bands

Computed from the formulas above.

| Band | Width | Near under | Near over |
|---|---|---|---|
| Pitch feminine 165–255 Hz | 7.54 ST | 155.74–165 Hz | 255–270.16 Hz |
| Pitch androgynous 145–175 Hz | 3.26 ST | 136.9–145 Hz | 175–185.4 Hz |
| Pitch masculine 90–155 Hz | 9.41 ST | 84.9–90 Hz | 155–164.2 Hz |
| Resonance feminine 1175–1300 Hz | 1.75 ST | 1141.6–1175 Hz | 1300–1338.1 Hz |
| Resonance androgynous 1100–1175 Hz | 1.14 ST | 1068.7–1100 Hz | 1175–1209.4 Hz |
| Resonance masculine 990–1100 Hz | 1.82 ST | 961.8–990 Hz | 1100–1132.2 Hz |
| Expressiveness 3–6 ST | 3 ST | 2.5–3 ST | 6–6.5 ST |

A 145–175 Hz pitch band reads 137 Hz near and 136 Hz outside, 185 Hz near and 186 Hz
outside; a custom 150–160 Hz band reads 142 Hz near and 141 Hz outside, 169 Hz near and
170 Hz outside.

## Why these margins

- **Measurement noise.** The band-edge tolerances are the p95 movement of each metric
  when the same recording is re-encoded: 2 Hz for median F0 (0.21 ST at 165 Hz) and
  0.2 ST for expressiveness. A margin of at least twice the tolerance keeps most of the
  near zone beyond noise.
- **Take-to-take spread.** Across short read utterances by one speaker in one session,
  median F0 varied by 0.42–1.00 ST (SD) in the public seed corpus, formant dispersion by
  0.9–3.2 %, and expressiveness by 0.14–0.68 ST. Barry et al. (1991) found mean F0 of
  2-minute stretches within one task ranging by about 0.5–2.6 ST. Near therefore means
  within an ordinary take-to-take variation of the band.
- **Pitch perception.** 1 ST is about three times the direct-comparison F0 JND for voices
  (about 2 %, Smith & Patterson 2005) and at or below the JND with natural variation in
  the stimuli (1.2–2.1 ST, Gaudrain & Başkent 2015), so listeners would not reliably
  separate a near value from the band edge in running speech.
- **Resonance perception.** The vocal-tract-length JND is about 7 % (Smith & Patterson
  2005), wider than the androgynous band, so a JND-sized margin would span the gap
  between reference bands. 0.5 ST (2.9 %) is above the codec noise with the ceiling
  search off (0.17 ST), above most speakers' within-session spread and below the JND.
  Dispersion has the weakest perceptual validation of the three metrics, which argues
  for the smaller margin.
- **Expressiveness.** No source reports a JND for F0 SD. 0.5 ST is above the 0.4 ST
  floor and near the top of the within-session spread; it is the least supported value.

The margins are judgment on that evidence.

## Wording

| State | Caption | Verdict sentence |
|---|---|---|
| Inside | inside your band | Median 200 Hz sits inside your 165–255 Hz target band |
| At the edge | at the edge of your band | Median 164 Hz is at the edge of your 165–255 Hz target band |
| Near | near your band, 9 Hz under | Median 156 Hz is near your 165–255 Hz target band, 9 Hz under |
| Outside | 46 Hz under your band | Median 119 Hz — 46 Hz under your 165–255 Hz target band |

Sides are "under" and "over" on every surface. A distance that rounds to zero reads
"just under" or "just over".

A metric whose evidence is low confidence puts "about" before the distance ("about
46 Hz under your band"). Confidence does not move the thresholds.

Surfaces that display resonance as apparent tract length in cm derive the state from the Hz
reading and band, then state the side and distance in cm. Length runs
opposite to dispersion (`cm = 17500 / Hz`), so a reading over the Hz band is under the cm
band. Lengths are rounded, so a reading just outside the band can equal its edge in cm; it
keeps the cm side and reads "just under" or "just over".

## Resonance before a published tolerance

Resonance has its margin now and no tolerance, so no floor and no "at the edge" state. A
value just across a resonance edge reads near rather than outside, so the codec flips
between WAV and MP3 move a value between inside and near. When resonance gets a tolerance,
the `2t` floor applies; if that tolerance comes out above about 17 Hz (half of the
roughly 34 Hz margin), revisit the margin.

## Practice

Practice's live gauge applies the same margins to the steadied value it already displays
(600 ms hold), never to raw frames.

## Custom bands

There is no minimum band width. Settings shows a note under a band narrower than one
semitone, because readings vary by about that much between takes and such a band reads
near or outside most of the time. Saving stays allowed. The default bands are all wider
than one semitone.
