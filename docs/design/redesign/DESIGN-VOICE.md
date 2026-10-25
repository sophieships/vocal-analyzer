# Vocal Analyzer — design system: voice, critique and handoff (Session 0, §7–9)

Part of the Session 0 design system; [DESIGN.md](DESIGN.md) is the index.

## 7. Voice and copy

**Names, always.** Pitch (detail: median pitch, Hz). Resonance (detail: formant dispersion, Hz, or cm when chosen). Expressiveness (pitch variation, ST). **your band** — never "target", "goal range" or "target band". profile (feminine / masculine / androgynous reference, or tracking only). reference ranges (the overlay; "gender coding" only as the setting's name). recording (an uploaded file) and take (a saved practice take).

**Headline patterns.** Past tense for a recording, present for live; second person; "under / over", never "below / above target". A headline names every metric that has a band and drops none. When the metrics' statuses differ, it says so: "Pitch and weight inside your band; resonance 46 Hz under." This rule governs the examples below and the rewrites further down.

- Your pitch sat inside your band.
- Your pitch sat 12 Hz under your band.
- Your resonance sat near your band, 15 Hz under.
- Your pitch and resonance both sat inside your bands.
- Live: inside your band · 46 Hz over your band · near your band, 9 Hz over
- Status phrases (one shared function, DESIGN.md §4): inside your band · near your band, 15 Hz under · 46 Hz under your band · about before the number at low confidence · at the edge of your band within the band-edge tolerance
- Delta: 11 Hz toward your band since last time · steady · 4 Hz further from your band
- No band: Your pitch was 181 Hz. (nothing more)

No verdict words: pass, score, feminine-leaning, good, bad, streak, missed. No praise, no exclamation marks, no "just".

**Where honesty copy lives — three places, once each.** (1) A provenance caption under every band: "from your feminine reference profile" / "your custom band". (2) One line per surface where reference ranges are drawn: "Reference ranges — an overlay you turned on, not a verdict." (3) The explain sheet, which carries the evidence tier, what the metric is not, and any condition in this take that lowered confidence; a small "conditions" chip on the metric opens it. Nothing else is footnoted. Citations, environment variables and model names stay in the docs behind "Read more".

**Sample profile.** Every example, canvas and Figma frame uses one sample profile, the feminine reference: pitch 165–255 Hz, resonance 1175–1300 Hz, expressiveness 3.0–6.0 ST. No other demo band is used for the same profile.

**Small rules.** Sentences, not middle-dot strings ("15 Oct, 0:03", not "Oct 15 · 0:03"). Errors name a condition of the recording or device. Progress says what is happening and how long. Numbers always with a unit.

**Five rewrites.**

1. *Studio verdict.* Before: "Feminine-leaning pitch, feminine-leaning resonance. Median 200 Hz sits inside your 165–255 Hz target band ✎. Resonance is tracking well too — both leads are in their target bands." After — headline: **Your pitch and resonance both sat inside your bands.** Subline: "Median pitch 200 Hz, resonance 1227 Hz. Bands from your feminine reference profile — change them." (The word "feminine" appears only on the underlay, if it is on.)
2. *Runtime download consent.* Before: three paragraphs. After — title: **Download the analyzer once? 42 MB.** Body: "Analysis runs in this browser, so it needs this one download. It stays for later visits and works offline. Your recordings never leave this device." Buttons: Download and analyze · Not now.
3. *Practice gauge tooltip* (~70 words, hover only). After — the explain sheet for "Live pitch": "Your pitch right now, updated 20 times a second, with the last eight seconds behind it. Gaps are moments the analyzer wasn't sure. This is a preview; the saved take gets a full reading afterwards." Evidence: live preview — not kept as a measurement.
4. *PVQD caption.* Before: "PVQD perception · severity 23 / 100 · CAPE-V VAS (predicted) · not a gender score · typical held-out error (MAE) on PVQD: 9.1". After — value **23 / 100**, label "Voice quality, estimated", caption: "How a clinician might rate overall voice quality, estimated by a model. It is not about gender. Typically off by about 9 points." Evidence: experimental.
5. *Settings resonance help.* Before: "The canonical, vowel-independent resonance metric (Reby & McComb 2003). Vocal-tract length (cm) is the same measurement; pick the unit under Display. ≈ 13.5–14.9 cm vocal tract". After — "Resonance": "How bright or dark your voice sounds, as one number for a whole recording. Higher is brighter. You can show it in centimetres of vocal tract instead, under Display — it is the same measurement." Hint: "1175–1300 Hz is about 13.5–14.9 cm."

---

## 8. Critique of the draft, and what changed

*Does any element come from the default list in section 5 of the context file?* The first draft had three leaks and one near miss. Middle dots had crept back into list captions, legends and axis labels ("15 Oct · 0:03", "Pitch · Hz") while the copy rules forbade them — all UI strings now use commas and parentheses. Arrows were doing double duty: "↑ 24 Hz toward your band" used the up-arrow for "toward", and the desktop delta used "→"; both now use the delta glyph (arrow into a lozenge) plus words, so direction on a scale is never confused with direction toward the band. The desktop header had a primary "Practice" button beside the "Practice" nav link — one of the duplicate calls to action the diagnosis complained about — and it is gone. The near miss is resonance's straw: it is the yellowest, palest warm hue I could give the metric without losing contrast, it never appears on a control or a status, and the old amber was an action colour; but it is the one place a reader could feel an echo, and it is flagged here deliberately. The dark page is still dark because a dark theme must be; what is gone is the amber, the glow, the rules, the mono and the grain.

*Is there exactly one meaning per colour?* Not in the first draft: the destructive button used error red, which gave red a second meaning ("this will remove something"). Destructive actions are now secondary buttons with explicit labels; red appears only on error notices and invalid fields. Progress bars use the accent, which I am counting as "control feedback" — a progress bar is the in-flight state of something the person pressed. Sage, stone and dusk share one axis (relation to the band) across the band-scale, the status word, the delta and chips; that is one meaning stated three ways, and it is written down as such.

*Could a person tell pitch from resonance by hue alone across Home, Studio and Practice?* Yes: sky and straw are on opposite sides of the wheel in both themes, and both carry the label, the number, the dot, the line and the live gauge. The weaker pair is pitch sky against status dusk in dark (both cool); they differ in chroma (dusk is a grey) and they never do the same job — dusk is only ever a connector or a word, sky only ever a dot or a line.

*Does the band-scale read at 24 px tall in a list row and at 300 px in Practice?* At 24 px the parts are a 4 px rail, a 10 px lozenge and a 12 px dot with a 2 px ring; the inside state in light was too faint (status.in.fill at 1.23 : 1 on white), so the fill was deepened to #C4E2D2 (1.4 : 1, still 4.7 : 1 under its ink). At 300 px and more the live zone is a full-width shape; in light it draws on surface.1 with a 1 px sage edge so it reads on a bright screen. The inline size drops edge numbers and the underlay on purpose.

*Does the light theme stand on its own?* It has its own values, a cool page tint rather than cream, split ink/line metric tokens, and it is demonstrated on half of every component board and on the phone Home. One thing to watch in Session 1: light cards on a light page rely on the 1.12 : 1 step between surface.0 and surface.1 plus radius — no borders — and that is deliberate, but dense lists may want the 16 px radius dropped to 12.

*Would a nervous first-time user feel judged by anything on the specimen?* The live screen showed "72 % inside so far" while the person was still speaking — a running score, which the whole system otherwise avoids; it now shows the exercise cue, and the percentage waits for the recap, after listening back and rating by ear. The reference words (masculine / androgynous / feminine) on the live gauge are the other risk, so Practice's underlay defaults to off even when coding is on. "211 Hz under your band" and "4 Hz further from your band" stay: they are measurements with a direction, and the person asked for real numbers.

---

### Revision 1 — what the five requests changed

*Accent.* accent.ink #AFA4FF sat 23° from status.out #A7ABDD on dark (and #4A3BCF beside #4F58A6 on light), with plum a short way further round, so an "outside your band" chip read as a selected control. Every chromatic replacement collided with something already on the wheel, so the accent became ink. Test on the "In context" cards: sage chip, dusk chip, red chip and an ink button are four things nobody could confuse. Every listed ratio is unchanged; the accent's own ratios went up (16.2 / 17.3 on-fill).

*Cards.* The desktop Home had been a grid of identical rounded tiles. The card-or-page rule above now decides: readings on the page, actionable units in cards. The three standings are drawn as one instrument; the phone stacks the same three without boxes.

*Near.* The 10 %-of-band-width rule was the UI inventing a number the analyzer already owns; the near state now reads the per-metric margin from the result. The three drawn states are unchanged.

*Icons.* Lucide, thirteen icons, shown on both themes on board 8.

*Tokens.* Board 9 prints `tokens.css` with `:root[data-theme="dark"]` and `:root[data-theme="light"]` blocks and the type scale as variables, the 17 Oct export of [`static/tokens.css`](../../../src/vocal_analyzer/web/static/tokens.css).

## 9. For the next sessions

Session 1 (Home): use the card band-scale for the three metrics, the delta under each, one "Next" card leading to Practice, the trend chart with its metric and range switches, the list row with inline band-scales and the confirm-with-undo bar. Session 2 (Studio): hero band-scales, the timeline per the chart conventions with resonance's band drawn, the explain sheet on every cell, "All metrics" as a section with the vowel charts inside it. Session 3 (Practice): the vertical live variant at 390 first, the transport replacing the tab bar, the recap with the card band-scale and the percentage only after rating. Session 4 (Settings and first run): targets first with the two-field band, the switch for gender coding, every notice through the notice component. Everything technical lives behind "Read more".
