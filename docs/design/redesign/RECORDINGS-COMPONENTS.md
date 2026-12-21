# Recordings components (Design system §5)

Specifications for the components shared by [Recordings library](LIBRARY.md) and [Recordings reading](STUDIO.md). Core §5 rules (44 px minimum hit targets, 2 px accent focus ring offset 2 px, radii) apply throughout.

## Recording row

- Surface `surface.1`, 12 px radius, 56 px minimum height.
- Shows display name, caption (month-first date, time of day only when another recording shares the day, duration: `"Jul 17, 7:42 pm, 4:11"`), median pitch in status ink over a small inline band-scale, and an always-visible 44 px borderless trash button (`"Delete <name>"`; never hover-only).
- Beside the trash, a 44 px ellipsis labeled "More actions for <name>" opens the reference controls for a saved recording with a readable analysis. Add a neutral **Reference** chip to the caption when the current goal uses this recording.
- **Select mode:** Replaces both actions with a 24 px checkbox on the left (`line` border, ink fill with check when selected).
- **Older analysis:** Appends `"Older analysis"` to the caption and shows Secondary Dense **Re-analyze** in the value slot.
- **Analyzing / open states:** Active jobs show a progress bar + **Cancel** in the band-scale slot; the currently open recording carries a 2 px outline and `aria-current="page"`.

## Transcript row

### Layout and playback cues

- One row per phrase: timestamp range button (`"Play 3:47–3:52"`, or single time `"0:09"` when within one second), voiced pitch-band share (`"34% inside"` in label type over a 3 px bar, omitted without a band), and phrase words in body type.
- Words mostly outside the pitch band (< 50% voiced frames inside) render bold in `status.out` ink—unless more than two thirds of the recording's voiced words sat outside, in which case no word is bold.
- Voiced stretches ≥ 2 s without words render as a compact 32 px `"No words"` row (counted as half a row in window sizing).
- Clicking a word seeks playback to it; `↑`/`↓` inside the list moves playback to the previous or next phrase and focuses its timestamp. The active row raises to `surface.1` (12 px radius) and the spoken word highlights on `surface.2`.
- **Responsive container:** Three columns (56 px min) on desktop (≥ 640 px) inside a scrollable window sized to 7.5 rows (shrinking down to 4 rows + cut bottom row on short viewports). On phones, rows stack (70 px min), showing the first 6 row-equivalents with Secondary **Show all N rows** (auto-expanding if playback reaches a hidden row).
- **Playback following:** During playback, the spoken row scrolls smoothly (instant under reduced motion) to one-third down the transcript window (or one-third down the viewport band between header and docked timeline on phones). User scrolling pauses following and shows centered Secondary Dense pill **Follow playback** (with active row time and `arrow-up`/`arrow-down` when off-screen); pressing it or seeking resumes following. Following never moves while the edit caret is active.

### Inline editing and confidence cues

- See [Transcript editing](TRANSCRIPT-EDITING.md) for interaction rules.
- **Desktop:** Fine pointers show a text cursor over words; clicking opens the row borderlessly on `surface.1` with a focus ring.
- **Touch:** **Edit** turns rows into inset `surface.0` fields (1.5 px `text.2` border on the open row), hides **Show Whisper's words**, and sticks the Transcript header bar below the app header while preventing timeline docking.
- **Underlines and popover:** Edited words show a 1.5 px dotted `text.2` underline; low-probability (< 0.5) unedited Whisper words show a 1 px wavy `text.3` underline. Hovering, focusing, or tapping an edited word opens a raised `surface.1` popover (max 22 rem wide): `"Whisper heard: …"` + Quiet Dense **Restore this phrase** (`rotate-ccw`).
- **Header controls and caption:** Header shows `"Show Whisper's words"` / `"Show your words"`, `"Re-analyze with your words"` (when edits post-date analysis), and `"Edit"` / `"Done"` on touch. Caption summarizes row counts, edit count (`"You edited N."`), bold/wavy legend when applicable, and pointer-appropriate edit hint.

## Timeline

- **Header:** `"Timeline"`, Explain control (explaining why F1–F3 spacing differs from whole-recording D4), window caption (`"Phrase 35, 3:47 to 3:52"`, `"Whole recording, 5:40"`), `−` / `+` zoom buttons, and **Phrase | Full** segmented control.
- **Lanes:** Single full-width canvas with Pitch (150 px default, 100 px floor) and Resonance (F1–F3) (110 px default, 72 px floor) lanes separated by 36 px (20 px floor), followed by a 28 px Words lane when a transcript exists, then the time axis (ticks ≥ 60 px apart).
  - Pitch lane draws the user's band (`band.lane` between 1 px `text.3` hairlines) and right-aligned edge labels inside a reserved right-edge column so contours and playhead never collide with labels.
  - Resonance lane plots `resonance_f1_f3.series` with **no band** (naming highest/lowest values on the right in the active resonance unit).
  - Contours draw in metric hue (2.5 px, round joins, gaps on unvoiced frames, dashed 4/4 clamping at lane edge on overflow).
  - Words lane (≥ 40 px/s) draws non-overlapping word labels (prioritizing the spoken word on `surface.2`), phrase-share bars underneath, and `"No words"` dashes on wordless stretches.
  - Playhead is a 2 px `text.1` vertical line spanning all lanes; clicking seeks and plays from that time.
- **Windowing:** **Phrase** fits the active transcript row; fixed spans center on the playhead and translate smoothly without re-bucketing on every tick.
- **Compact phone variant:** Docked timeline uses 56 px / 48 px lanes (12 px gap), window caption + **Phrase (4 s) | Full** segmented control only.

## Cursor readout

- Raised `surface.1` card (1 px `line` border, 12 px radius, tabular caption type) offset 12 px beside the pointer (flipped near the right edge) with a 1 px `text.2` vertical hairline across the lanes.
- Displays timestamp + spoken word (`"3:47.4 “Why”"`), `"Pitch"` with status phrase in status ink, and `"Resonance (F1–F3)"` in the selected unit (omitting unvoiced metrics).
- On phones, sits 4 px above the docked timeline header beside the finger's x-coordinate so the finger never obscures it.

## Play bar

- **Desktop (≥ 640 px):** Sits below the timeline time axis and pins to the bottom of the reading column (`surface.1`, top `line` border) while its anchor is below the viewport. Controls: 44 px accent Play, elapsed time, `"Seek within recording"` waveform scrubber (160 bars, 12 px knob, `←`/`→` ±1 s, `Shift` ±5 s), total time, **Loop phrase** (`repeat` icon, repeats active transcript row with −0.1 s / +0.3 s padding, disabled without transcript), and `1×` speed button.
- **Phone (< 640 px):** 44 px bar docked above the tab bar: 36 px Play circle (44 px hit), `"3:50 of 5:40"`, Loop phrase, underlined `1×`, and a 2 px top progress/seek rail.
- **No audio:** Shows `"No audio"`; disables Play, Loop phrase, and `1×` while keeping timeline scrubbing active. Compare uses the same bar without Loop phrase.

## Select bar

- Shows `"N selected"`, **Compare** (enabled at exactly 2), and **Delete** with trash icon (enabled at ≥ 1). Replaces the phone tab bar while selecting; sticks to the bottom of the desktop library list from 640 px.

## Confirm delete

- Centered dialog (≥ 640 px) or bottom sheet (phone) with Secondary **Cancel** (focused) and Secondary **Delete** (never red). States the recording name/caption (or count and date span for batch deletes), whether Practice records are also removed, and `"This can't be undone."`
