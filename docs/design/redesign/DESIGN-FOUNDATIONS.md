# Vocal Analyzer — design system: foundations (Session 0, §1–3)

Part of the Session 0 design system; [DESIGN.md](DESIGN.md) is the index.

## 1. Rationale

**Who it is for.** Someone changing how their voice is perceived — most often a trans woman, sometimes a trans man or a non-binary person, occasionally a hobbyist or researcher. They practise alone, daily, on a phone held at arm's length, and review on a laptop. Many arrive anxious: other tools and forums have told them their voice "passes" or doesn't. They want real numbers, and they want to not be graded.

**What it should feel like.** A private instrument, not a dashboard: calm, warm, exact. The nearest objects are a good tuner and a well-kept journal. The person should feel accompanied, and always able to see where they are and which way they moved, without ever being handed a verdict.

**The four choices that make it look like itself.**

1. **One idiom: the band-scale.** A quiet rail, the person's band as a soft lozenge on it, their value as a dot in the metric's own colour. When the value is inside, the lozenge fills sage; when it isn't, a thin connector runs from the dot to the nearest edge and the distance is written next to it. The same shape at three sizes (list row, Home card, Studio hero), and the same parts stood upright for the live gauge in Practice. It replaces the LED meter, the gradient spectrum, the mini-meter, the position strip and the ring. A person learns one thing.
2. **Three metric hues, and nothing else chromatic on data.** Pitch is sky, resonance is straw, expressiveness is plum, and each is used everywhere its metric appears: label, number, chart line, dot, live gauge. Status is carried by tinted neutrals (sage, stone, dusk). The accent is ink itself — text.1 filled (buttons, the Practice and Stop circles, the switch-on track, progress) or underlined (links, quiet buttons) — and it exists only on controls. Red exists only on errors. So on any surface, a clear colour means "which metric", a tinted neutral means "where against my band", filled or underlined ink means "you can press this", and red means "something went wrong".
3. **One humane typeface.** Atkinson Hyperlegible Next, designed by the Braille Institute for reading at distance and with low vision — which is exactly the live-readout situation. One variable family from 13 px labels to a 96–128 px readout; tabular lining figures from the same face, so there is no monospace; sentence case everywhere; no eyebrow labels.
4. **Shape over rules.** Sections are grouped by surface and space, never by hairlines. Three surface steps of the same ink, soft radii (12 / 16 / 999), and no glow, grain, vignette or entrance animation. Motion is the data: the marker, the trace, the playhead.

**Rejected, and why.** Amber as a do-everything colour (it meant action, warning, near, and away at once). A chromatic accent at all: the wheel already holds seven meanings, and every candidate sat beside something — iris beside dusk and plum (so an "outside your band" chip looked like a selected control), teal beside sage and sky and on top of the light-theme pitch ink, orange beside straw and the salmon error ink and one step from amber, violet still family with dusk and plum. Ink is maximally apart from every hue and is the most instrument-like answer: a tuner has one black button. The ring (bends a linear quantity, hides which way is up, wastes its centre). LED meters, gradient spectra and position strips (they score; a 24-segment bar invites "fill it up"). Pink/blue or red at the ends of the reference ramp (they turn a population overlay into a verdict). Monospace numerals and tracked uppercase kickers (console idiom). Middle-dot meta strings (machine idiom). Grain and glow (decoration pretending to be mood). Verdict headlines such as "Feminine-leaning pitch" (the reference label is an overlay the person opted into; it belongs on the scale, not in a sentence about them). Cream paper for light (it is the current default and reads as "drafting"). A second display face (a serif would add warmth but also a second voice; the product has one).

---

## 2. Color

Dark ("night ink") and light ("morning paper") are peers with their own values. Light is a cool grey-lilac page with white cards — not cream. Dark is three steps of a violet-cast ink. Nothing in either theme is an inversion of the other; metric hues in light are split into an **ink** (text, ≥ 4.5 : 1) and a **line** (charts, ≥ 3 : 1) because a line that passes 4.5 : 1 on white is too dark to feel like colour.

### 2.1 Dark

| Token | Hex | Role (one meaning) | on s0 | on s1 | on s2 |
|---|---|---|---|---|---|
| surface.0 | #141319 | page | | | |
| surface.1 | #1D1C24 | card, sheet, list | | | |
| surface.2 | #28272F | control, rail, raised | | | |
| line | #36353F | control edges and chart axes only | | | |
| text.1 | #F1EFF4 | headlines, values, body | 16.2 | 14.8 | 12.9 |
| text.2 | #B4B1BC | captions, secondary body | 8.8 | 8.0 | 7.0 |
| text.3 | #948F9C | labels, ticks, placeholders | 5.9 | 5.4 | 4.7 |
| accent.ink | #F1EFF4 (= text.1) | links and quiet buttons, always underlined; nav underline; focus ring; switch-on; progress | 16.2 | 14.8 | 12.9 |
| accent.fill / accent.on | #F1EFF4 / #141319 | primary button, Practice and Stop circles (16.2 : 1 on-fill) | | | |
| error.ink / error.fill | #FF8E86 / #5A2A2B | errors only (5.3 : 1 on-fill) | 8.3 | 7.6 | 6.7 |
| status.in.ink / fill | #8FD0AB / #2A4A3B | inside, or closer to, your band (5.5 on-fill) | 10.4 | 9.5 | 8.3 |
| status.near.ink / fill | #B4B1BC / #3A3944 | near your band, or unchanged (5.4 on-fill) | 8.8 | 8.0 | 7.0 |
| status.out.ink / fill | #A7ABDD / #383C5C | outside, or further from, your band (4.8 on-fill) | 8.4 | 7.7 | 6.7 |
| metric.pitch | #72C9EC | sky — ink and line | 9.9 | 9.1 | 7.9 |
| metric.resonance | #E5C062 | straw — ink and line | 10.6 | 9.7 | 8.5 |
| metric.expressiveness | #DE93C7 | plum — ink and line | 8.0 | 7.3 | 6.4 |
| ref.1 / ref.2 / ref.3 | white at 6 % / 11 % / 17 % | reference-range underlay | | | |
| band.lane | white at 9 % | the band on charts | | | |

### 2.2 Light

| Token | Hex | Role | on s0 | on s1 | on s2 |
|---|---|---|---|---|---|
| surface.0 | #F2F1F6 | page | | | |
| surface.1 | #FFFFFF | card, sheet, list | | | |
| surface.2 | #E8E6EE | control, rail, raised | | | |
| line | #D6D3DE | control edges and chart axes only | | | |
| text.1 | #1B1A21 | | 15.4 | 17.3 | 14.0 |
| text.2 | #56545F | | 6.6 | 7.4 | 6.0 |
| text.3 | #66636F | | 5.2 | 5.9 | 4.8 |
| accent.ink | #1B1A21 (= text.1) | links and quiet buttons, always underlined; nav underline; focus ring; switch-on; progress | 15.4 | 17.3 | 14.0 |
| accent.fill / accent.on | #1B1A21 / #FFFFFF | primary button, Practice and Stop circles (17.3 : 1 on-fill) | | | |
| error.ink / error.fill | #BE2F3A / #FBE3E4 | (4.7 on-fill) | 5.1 | 5.7 | 4.6 |
| status.in.ink / fill | #266A4B / #C4E2D2 | (4.7 on-fill; fill is 1.4 : 1 on white so a 10 px lozenge still reads) | 5.8 | 6.5 | 5.2 |
| status.near.ink / fill | #66636F / #E4E2E9 | (4.6 on-fill) | 5.2 | 5.9 | 4.8 |
| status.out.ink / fill | #4F58A6 / #DEE0F4 | (4.9 on-fill) | 5.7 | 6.4 | 5.2 |
| metric.pitch.ink / line | #0A6C90 / #1A83AB | line: 3.8 / 4.3 / 3.5, and 3.1 on status.in.fill (the live zone) | 5.3 | 5.9 | 4.8 |
| metric.resonance.ink / line | #785700 / #A47A05 | line: 3.5 / 3.9 / 3.2 | 5.9 | 6.6 | 5.4 |
| metric.expressiveness.ink / line | #973C7C / #BB4F9B | line: 4.0 / 4.5 / 3.6 | 5.7 | 6.5 | 5.2 |
| ref.1 / ref.2 / ref.3 | #1B1A21 at 5 % / 10 % / 16 % | reference-range underlay | | | |
| band.lane | #1B1A21 at 7 % | the band on charts | | | |

Every body and label pair is ≥ 4.5 : 1 on all three surfaces; every chart line is ≥ 3 : 1. Fills (`*.fill`) are only ever behind their own ink or behind text.1.

**Essential graphics.** A trace, marker or boundary edge that carries a reading reaches 3 : 1 against the background it is drawn on, measured after alpha compositing, in both themes. A fill below 3 : 1 (the light in-zone, a band lozenge) carries an edge or a word that does reach it. `tests/test_web/graphic-contrast.test.mjs` composites each named graphic from `tokens.css` and checks it; a graphic added to a component gets a row there.

### 2.3 Rules

- **One meaning per colour.** Ink as accent: controls (buttons filled; links and quiet buttons underlined with a 1.5 px line offset 3 px; nav underline; focus ring; switch-on; progress bars; the current transcript word at ink 20–25 % because it is a seek control). Because the accent is a neutral, the underline or fill is what says "pressable" — plain ink text is never a control, and a control is never plain ink text. Red: errors. Sage / stone / dusk: the one axis "relation to your band" — inside-or-closer / near-or-unchanged / outside-or-further; used on the band-scale fill and connector, the status word, the delta, and status chips, nowhere else. Sky / straw / plum: the metric, wherever it appears. Destructive buttons are **secondary** buttons with an honest label ("Delete recording"), never red.
- **Roles.** Each thing on a surface takes its colour from its role:

  | Role | Examples | Colour |
  |---|---|---|
  | A measured metric | the reading's number, its chart line and dot, the live trace and marker | the metric hue (sky, straw, plum) |
  | Relation to the band | band-scale fill and connector, status word, delta, status chips | sage / stone / dusk, always with a word or a position |
  | Instruction | a prescribed contour or syllable line, a target band, the current prompt and step | text.1–text.3, ref.*, band.lane |
  | Reference | reference-range underlay, band edge numbers, axes | ref.*, text.3, line |
  | Progress | progress bars, the on-contour or step count, the undo life line | accent (ink) or text.1 |
  | Action | buttons, links, the circles, focus | accent (ink) |
  | Error | error notices and field errors | error.* |

  A prescribed shape fills sage only while the voice is inside it (PRACTICE.md); before and between takes it is neutral. Inside is never colour alone: the lozenge fills and the status word says "inside", or the marker sits within the zone.
- **Reference ranges** are one neutral at three opacities, ordered along the scale, with the words *masculine · androgynous · feminine* beside them. No hue is attached to any end. They draw for pitch and resonance only: expressiveness gets no reference underlay, because its ranges are not gendered. They draw only when gender coding is on. Practice's live gauge follows the Gender coding setting unless Practice sets its own (SETTINGS.md), and its ramp shows the words only before a take, because a word at the bottom of a live gauge is not what a nervous person needs while speaking.
- **Hue is never the only carrier.** Inside = filled lozenge; outside = connector whose length is the distance; practice vs reading on charts = dashed vs solid; A vs B in compare = full vs the same hue at opacity 0.45.
- **No hairlines between sections.** `line` is for control edges and chart baselines. Separation is surface steps and space.
- **Card or page.** A card (surface.1, radius 16) is for a thing the person acts on as a unit, or one of many of its kind: list rows, notices, sheets, the Next card, settings groups, chips. Readings sit directly on the page: the three standings on Home are one instrument in one row (three stacked on a phone), as are the trend chart, the Studio hero reading, the timeline and the live gauge. Never a card for decoration, and never a card inside a card.

---

## 3. Typography

**Family.** Atkinson Hyperlegible Next — SIL OFL, variable 200–800, `@fontsource-variable/atkinson-hyperlegible-next` 5.3.0 (static weights in `@fontsource/atkinson-hyperlegible-next`). Verified on the shipped woff2: lining figures by default, `tnum` present, all ten tabular digits at 632 units. Fallback stack: `"Atkinson Hyperlegible Next", "Atkinson Hyperlegible", system-ui, sans-serif`. No second family; no monospace.

**Why this one.** It was drawn for people reading at a distance and with low vision: unmistakable 1 / l / I, open bowls, a slashed-feel zero. A live pitch readout on a phone at arm's length is that brief. It is warm without being rounded-cute, and it is rare enough in product UI that the app will not look like anything else.

**Scale.** Base grid 4 px. All line heights land on 4 px multiples.

| Role | Size / line | Weight | Notes |
|---|---|---|---|
| Live readout | 96 / 1.0 (phone), 128 / 1.0 (desktop) | 500 | `tnum`, tracking −0.02 em, metric hue; unit at 0.4 em, 500 |
| Headline number | 44 / 1.05 (34 on phone cards) | 600 | `tnum`, −0.01 em, metric hue |
| Page title | 28 / 1.2 (24 phone) | 600 | −0.01 em, one per surface, in the person's language |
| Section title | 20 / 1.3 | 600 | |
| Body | 16 / 1.5 | 400 | text.1 |
| Caption | 14 / 1.45 | 400 | text.2 |
| Label | 13 / 1.3 | 500 | text.3; the minimum size anywhere; never tracked, never uppercase |

**Numbers.** `font-variant-numeric: tabular-nums lining-nums` on every element that shows a number (readouts, cells, inputs, axis ticks, list meta). Units follow the number with a normal space: `200 Hz`, `2.1 ST`, `14.3 cm`. Ranges use an en dash without spaces: `165–255 Hz`. Dates `15 Oct`, durations `0:42`, percentages `72 %`.

**Sentence case throughout.** Buttons, labels, chips, tab names, section titles. Product and exercise names keep their capitals ("Vocal Analyzer", "Pitch glide").

**125 % text size.** "125 % text" means Safari page zoom at 125 %. Labels are at most two words; a value and its unit never break; cards grow rather than clip.
