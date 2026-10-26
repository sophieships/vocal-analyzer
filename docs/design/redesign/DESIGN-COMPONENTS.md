# Vocal Analyzer — design system: band-scale, components and shell (Session 0, §4–6)

Part of the Session 0 design system; [DESIGN.md](DESIGN.md) is the index.

## 4. The band-scale

The one idiom for "my value against my band". Parts, in drawing order:

1. **Rail** — the full scale, surface.2, rounded.
2. **Reference underlay** (optional) — three steps at ref.1/2/3 just below the rail, with words at hero size only. Pitch and resonance only; expressiveness never has one, because its ranges are not gendered.
3. **Band** — the person's band as a lozenge on the rail: surface.2 with a 1 px inset `line` edge; **filled with status.in.fill and no edge when the value is inside**. Edge numbers in label style under each end (card and hero sizes).
4. **Connector** — a 2 px line from the dot to the nearest band edge when the value is outside: status.near colour within the near margin, status.out beyond it. Its length *is* the distance.
5. **Dot** — the value, a circle in the metric hue with a surface.1 ring so it separates from the band.
6. **Value and status word** — the number in the metric hue; the status phrase in the status colour ("inside your band", "near your band, 15 Hz under", "46 Hz under your band").

**Scale.** The band ± one band width, clamped to the metric's supported range, so the band sits in the middle third. If the value falls outside that, the scale extends on that side to include it plus 10 %, and the edge numbers say so. The same rule (band ± one width, clamped, extended to fit) sets the value axis of every chart that draws a band: the Studio timeline lanes, the Home trend and the Practice plot, so a value outside the band can always be drawn. The live variant fixes its scale for the whole take (band ± one width, at least 80–320 Hz for pitch) and pins an off-scale value at the end as a half-dot with a chevron; the number always tells the truth.

**Status.** In: inside the band, inclusive edges. Near: outside the band by no more than the per-metric near margin the analyzer defines — a bounded margin that the UI reads from the result, never a constant of its own; an arbitrarily large overshoot is never near. Out: anything further. No band (tracking-only profile): rail and dot only, no lozenge, no status word, caption "no band".

**Status phrases.** One shared function generates them for every surface (#905); no surface writes its own. Inside: "inside your band". Near: "near your band, 15 Hz under". Out: "46 Hz under your band" ("over" likewise). At low confidence "about" goes before the number ("near your band, about 15 Hz under"). Within the band-edge tolerance (`docs/design/band-edge-tolerance.md`) the phrase is "at the edge of your band". The near margins are served by the analyzer with the result; the client holds no margin constants.

**Sizes.**

| Size | Where | Track | Rail | Band | Dot | Edges | Underlay |
|---|---|---|---|---|---|---|---|
| Inline | list rows | 24 px | 4 | 10 | 12 (2 ring) | no | no |
| Standing (was "card") | Home standings, Practice recap, Studio cells — on the page, not in a card | 48 px | 6 | 16 | 18 (3 ring) | yes | 5 px, no words |
| Hero | Studio reading | 72 px | 8 | 26 | 30 (3 ring) | yes, 14 px | 8 px, with words |

**Live variant (Practice).** The same parts stood upright, filling the screen. Compared for a phone at arm's length:

- *Ring (current)* — rejected. A linear quantity bent into an arc; "higher" becomes "clockwise"; the band is short and the dot's travel is curved, which peripheral vision tracks poorly; the centre fights the number; two rings halve the size; it looks like a speedometer, a performance idiom.
- *Horizontal* — right for every static size because it sits in reading flow, but in portrait it has ~340 px of travel, the marker moves sideways while the person thinks up/down, and the trace would have to fall down the screen.
- **Vertical — recommended.** Pitch up = up, matching how people talk about pitch and how the Studio timeline draws it. The band becomes a **zone across the full width** — the largest possible shape for peripheral vision — and it fills sage while the value is inside. The marker is a 26–30 px dot at the right end of the trace with a 2 px guide line across the width at 35 %, so "now" and "the last eight seconds" share one axis. The phone's long axis gives 400 px or more of travel. "Both" is two columns, each up = up; live resonance has no band and no zone, and says so once (#662). At arm's length a 14 px number is unreadable and a dot is a dot, but a 140 px-tall sage zone changing state is a shape. The decision is: make the thing that changes a shape, not a glyph.

In the light theme the live zone draws on a white bed (`--gauge-bed`, surface.1) and carries a 1.5 px edge of status.in.ink (`--gauge-zone-edge`, 6.5 : 1 on the bed) while inside, so the full-width zone reads on a bright screen. The fill alone is 1.2 : 1 on the bed and the edge at 60 % was 2.7 : 1, under the 3 : 1 for essential graphics (DESIGN-FOUNDATIONS.md §2.2).

Motion on the live variant is data only: marker and trace at the packet rate (20 Hz), zone fill cross-fades in 160 ms. Glance dims the whole gauge to 30 %; Blind replaces it with the Blind card. Uncertain pitch (`pitch_ambiguous`) is a gap in the trace, never a colour change.

---

## 5. Core components

All interactive controls are 44 px tall (40 px in dense rows), radius 12; cards 16; chips 999. Focus is a 2 px accent ring offset 2 px from the control, identical everywhere. Touch targets never below 44 px even when the drawn control is smaller (the explain control is 28 px drawn, 44 px hit).

**Hit areas.** Every active control's hit rectangle is at least 44 × 44 px at 100 % text, and at 200 % text it is still reachable and does not overlap a neighbouring control's. A control drawn smaller (a chip, the explain circle, a text link in a row) keeps its drawing and extends its hit area with an inset `::after` on its own class: `position: absolute` inside the `position: relative` control, `inset` set to the negative half-difference to 44 px on each short side (`button.va-chip::after { inset: calc((28px - var(--target-min)) / 2) 0 }`). Where neighbours sit closer than the extension, the gap grows instead; the hit areas never overlap. Controls that must meet this when they land: Keep today's target, Next line, Snapshot, Pin last saved take and Clear (32 px in the practice drafts), the step Back and Next (36 px), the assessment actions (40 px), Tour Close (28 px) and the Settings reset controls.

- **Icons.** Lucide (ISC, npm `lucide`, tree-shakable SVG): 24 px grid, 2 px stroke, round caps and joins; 20 px at 1.75 px inside 44 px buttons; always outline, always `currentColor`, never filled. The thirteen the app needs: microphone `mic`, stop `square`, play `play`, pause `pause`, upload `upload`, download `download`, settings `settings`, theme `sun` / `moon`, explain `circle-help`, overflow `ellipsis`, delete `trash-2`, warning `triangle-alert`, error `circle-x`. Icon-only buttons carry an `aria-label`; decorative icons are `aria-hidden`. An icon takes its control's text colour; error.ink only inside an error notice; the delete icon is never red because the undo bar makes delete safe. Lucide over Phosphor because it has one weight (no fill/outline mixing to police) and its 2 px stroke matches the band-scale connector and the playhead.
- **Buttons.** Primary (accent.fill = ink, one per view). Secondary (surface.1 with `line` edge; also for destructive actions — the label does the work: "Delete recording", "Remove take"). Quiet (ink text, underlined, for in-text and tertiary actions: "Not now", "Reset to profile"). Icon (44 px square, `line` edge, `aria-label`). Disabled at 45 % opacity with the reason in the label where there is room ("Save or discard the take first").
- **Segmented control.** surface.2 track, 3 px inset, the chosen segment raised to surface.1 with a soft shadow — chosen is raised, not coloured. For 2–4 short, exclusive options (Pitch | Resonance | Both; Guide | Glance | Blind; Phrase | Full recording).
- **Switch.** 48 × 28, knob 20; off = surface.2 track with text.3 knob; on = accent.fill track with accent.on knob. The one control for every on/off setting, including gender coding on every surface.
- **Select.** Native `<select>` styled as a 44 px field with `line` edge and a chevron; the chosen option always fully visible.
- **Text / number input with unit.** 44 px field, the unit inside the field at the end in label style. A band is two fields and the word "to". Validation sits under the field in words, in error.ink, with the field edge in error.ink.
- **List row.** surface.1, radius 12, 56 px min: name and a caption line (date, duration, type as a sentence — "15 Oct, 0:03, recording"), an inline band-scale, the value in its status colour, and an always-visible overflow menu (⋯) — never a hover-only ×. An analyzing row shows a progress bar in the band-scale slot with Cancel.
- **Section header.** Title (20/600), optional caption, optional action or segmented control at the end. No rule above, no kicker, 32–40 px of space before it.
- **Explain control and sheet.** A 28 px circle "?" (with the word "Explain" where there is room). Opens a bottom sheet on phones and an anchored popover on desktop with identical content in a fixed order: metric dot + name + detail name; plain explanation (≤ 2 sentences); "What it is not" when a metric invites misreading; **evidence block** — the tier as a five-step strip in the catalog's order (externally anchored → externally validated perception → continuity-tested → descriptive only → experimental; Sophie, 2026-10-24 on #899) with one sentence on what that tier buys; conditions in this take that lowered confidence, only when there are any; Read more and any setting that affects the metric. Never a hover tooltip, never a native `title`.
- **Notice.** One component, three kinds, actions at the end (at most two, the recovering one first). Progress: accent icon and bar, title says what is happening, caption says how long; never breathes. Warning: text.2 icon, neutral surface. Error: error.fill surface, error.ink text and icon. Titles are in the person's terms; errors name a condition of the recording or device, never a trait of the voice. Notices sit at the top of the content column, newest first, and never cover content. Replaces the single status line and every inline box.
- **Confirm with undo.** Destructive actions act at once; the row is replaced for 8 s by a focusable bar — "Deleted reading-week-3.wav · Undo" — with a thinning progress line, then it is gone. No question first. Only when undo is impossible (an unsaved recovered take, removing the runtime) a sheet asks and names exactly what is lost, with a secondary (not red) confirm button. No native dialogs anywhere.
- **Chips / tags.** 28 px, surface.2 and text.2 for types and states ("Practice", "Analyzing…", "Experimental"); status chips in status fill/ink; metric chips carry a dot in the metric hue. Chips describe, never judge.
- **Delta.** Shape and colour together: an arrow pointing into a small lozenge (toward, sage), out of it (away, dusk), or a dash (steady, stone), followed by words: "11 Hz toward your band since last time", "4 Hz further from your band", "steady". Compares distance to the band, never raw up/down.
- **Charts (canvas and SVG, both themes).** Lines: metric line token, 2.5 px, round joins; uncertain pitch is a gap. Practice series: same hue, dashed 5/5, hollow dots; the latest reading is the larger dot. Band: one neutral lane (`band.lane`), radius 6, edge numbers at the right in text.3 — drawn for every metric with a band, resonance included. Value axis: the band-scale's scale rule (§4), so values outside the band stay on the plot. Reference underlay: three horizontal steps at ref.1/2/3 behind the band with words at the right, only when coding is on, and never for expressiveness. Playhead: text.1, 2 px, 12 px triangle at the top; click or ←/→ seek ±1 s, Shift ±5 s, the same on every surface. Axes: one baseline in `line`, no gridlines, y numbers inside the plot at the right (so the left edge is flush at 390 px), time as m:ss. Legend: line samples with words on the title row, only when two series are present. Transcript words: surface.2 boxes, the current word at accent 20–25 %. Compare: the newer take at full strength, the older in the same hue at opacity 0.45 (`--chart-older-take-alpha`) — never a second hue. Vowel charts: everything derived from formants in the resonance hue; categories are labels, not colours. Motion: playhead and live trace only; reduced motion steps the playhead at 4 Hz.

---

## 6. App shell

**Wordmark and icon.** "Vocal Analyzer" in the text face at 600, −0.01 em. The icon is three rounded bars in accent.on on an ink rounded square (radius 9/32; white bars on near-black in dark, the reverse in light): a value with its band either side — the band-scale, not a waveform. It works at 16 px.

**Desktop (1280).** Header 64 px: wordmark, then Home · Studio · Practice as text links with the link underline (`--underline-thickness` at `--underline-offset`) in ink on the current one, which also carries `aria-current="page"` (none is current on Settings, which the gear opens); at the right, the theme toggle (sun/moon icon button) and Settings (gear). Practice is reached from the nav and from the "Next" card on Home — there is no second header button. Page frame: content max 1120 px, gutters 80 at 1280 (32 below 1024), a 12-column grid with 24 px gaps. Vertical rhythm: 32 px from header to first section, 40 between sections, 56 between the three standings, 24 between cards, 20–22 inside cards, 4 px base. Home's standings are one instrument in one row on the page, the trend sits on the page beside the Next card, and the recordings are rows.

**Phone (390).** Header 56 px: wordmark at the left, theme toggle at the right. It has four states (`data-state` on `.va-header`):

- **Rest:** wordmark and theme toggle.
- **Scrolled:** once the page's `h1` passes under the header, 48 px on `--surface-1` with the page name in place of the wordmark.
- **Back:** a sub-page (Studio's reading, a Settings sub-page) shows a chevron with the parent's name ("Library"), the sub-page's title, and at most two trailing icon actions. The button is named "Back to <parent>"; under 20 rem of header the parent's name hides and the chevron stays.
- **Running:** Practice puts the exercise and feedback chips in the header's slot; the wordmark and the toggle give way to them.

The states are set through `shell.setBack()` and `shell.setHeaderSlot()` (`web/app/shell.ts`); a slot wins over Back, and Back over Scrolled. The three standings stack on the page with 22 px between them; Next is a card below. Bottom tab bar 84 px (plus safe area): Home · Studio · **centre circle** · Settings (Session 5, SYSTEM-STATES.md §5). The centre circle is a raised 60 px ink circle: it reads Practice and opens Practice on Home, Studio and Settings, and reads Start on Practice, where it starts a take as Practice's own Start does and is named "Start a take" so the two Start buttons are told apart. A surface sets the circle with `shell.setActionCircle({label, name?, icon, onActivate})`. Gutters 16; cards full width; one column. While a take runs, the tab bar is replaced by the transport (elapsed time, a 72 px Stop, status) and the header reduces to the exercise chip and the gauge/feedback chips — chrome recedes.

**Theme.** Follows the system by default; the toggle in the header overrides and the choice also lives in Settings › Display. Settings is the gear at the top right on desktop and the Settings tab on phones; it opens as a page (desktop) or full-height sheet (phone) with Targets first.

**Help and Benchmarks.** Both are rows in Settings → More settings (phone) and in the desktop Settings index; Benchmarks shows only in the installed app, which serves them. The app has no footer (Sophie, 2026-10-24 on #899). The browser build's "Source code and licenses" and "Notices" links, which its licence requires on every page, are a caption line at the end of every page (`#release-links`), not a footer.

**Offline chip.** While the browser reports no connection, a neutral "Offline" chip with the wifi-off icon sits before the theme toggle, on both sizes. Pressing it dispatches `va-offline-notice` so the offline notice can open again.
