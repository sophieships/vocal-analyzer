# Settings and first run — Session 4 decisions

Canvas: "Vocal Analyzer — Settings and first run" (Claude Design canvas). Built on the Session 0 system (installed on the canvas as `ds/vocal-analyzer`); new classes are `st-*` (settings) and `fr-*` (first run) in `project/va.css`, all on tokens. Those are canvas names; the app uses the `va-` names in README.md. Revision 1 (same day) applied the self-critique below.

## Save model: auto-save, confirmed beside the control
- Every control saves on commit: a switch, segment or radio on change, a band edge on drag end, key-up (400 ms settle) or field blur, an access key on paste. No Save button, no save bar, no "Check" buttons.
- The status sits next to the control that caused it: "Saving…" (text.3, spinner), "Saved" (text.2, check, clears after a few seconds), "Didn't save · Retry" (error.ink). Invalid input never saves: the field shows the reason under it and says what is still in effect ("Not saved: your band is still 165–255 Hz", "Not saved: still 75–600 Hz"). The bands and the pitch search range validate the same way.
- Partially saved (installed build writes config and preferences separately): shown on the group that spans both — "Profile saved; your bands didn't. Retry bands" — plus one error notice at the top of the section while anything is unsaved.
- Creating things is an action, not a setting: "Add reference", "Export backup", "Download now".

## Destructive actions: undo first, confirm only when undo can't exist
- Act at once with the 8 s undo bar: reset to profile (the link becomes "Undo reset"; the reset is saved when the bar ends, or when you leave Settings or the page), Restore defaults in Analysis (names what you had), delete a speaker reference, delete stray files, remove an old runtime version, reset a page layout.
- Confirm sheet, then undo: restoring a backup (the sheet says what is added and what is replaced; the undo bar after it removes what was added and puts your settings back).
- Confirm sheet only: removing the current analysis runtime (re-downloadable, 42 MB).
- No global "Reset to defaults".

## First run (4 screens, skippable, re-enterable)
1. Choose a starting point. The lead says each reference "describes voices listeners tend to hear that way, not you". Four choices, each with its pitch band on a shared inline band-scale. Continue is disabled until one is chosen. **Skipping starts on tracking only, never on a silent feminine default.**
2. How your band reads: two worked examples (inside fills, outside draws the distance; "a distance, not a score"), and the reference ranges switch, off by default. It says "the feminine reference you chose", not "your feminine profile". Tracking only gets its own version.
3. Privacy, per build: "Your voice stays in this browser" / "Your voice stays on your computer".
4. Where to start: Practise live or Analyze a recording, or go to Home.
The footer (Continue, Back) is sticky so it stays reachable at 125 % text. Re-entry: "Run first-time setup again" in the Targets header and in Layout and setup. Settings repeats the "describes those voices, not you" line once, under Profile.

## Targets
- The profile is a radio group of four, not a select.
- Each band is edited on the band-scale itself: two ink handles (44 px hit, arrow keys ±1 step, Shift ±10) plus two number fields. The scale is fixed while editing (pitch 80–320 Hz, resonance 900–1500 Hz or 11.5–19.5 cm, expressiveness 0–10 ST). The last recording's dot is drawn on it, so the editor is its own live preview, with one sentence saying where that recording sits.
- A custom band shows the profile's band as an outline; "Reset to profile" appears.
- Switching profile keeps custom bands: each one stays on top of the new profile, and its caption names the new profile ("Custom, from your masculine reference profile."). Nothing is replaced, so the switch has no undo bar.
- Until a profile is chosen, none of the four is selected and the bands read as tracking only, with "Pick a profile above to set your bands."
- Each editor's caption names where the band comes from: "From your feminine reference profile." or "Custom, from your feminine reference profile."; with gender coding off, "your reference profile". The last recording's sentence uses the shared status phrase: "Your last recording, 150 Hz, sits 15 Hz under your band."
- Resonance edits in whichever unit Display uses; in cm the scale runs short to long, so the reference words read feminine to masculine.
- Desktop only: a "How it reads on Home" preview (three standings) and a Practice mini-zone. On phones it is dropped, because the editor already shows the same thing.
- Tracking only shows the three measurements as dots on rails with "No band", and no editors.

## Phone hierarchy
On a phone, Settings is the right-hand tab of the tab bar (Home · Studio · centre circle · Settings, SYSTEM-STATES.md §5) and opens as a full-height sheet: title, one sentence about saving, then Profile and bands fully open (the focal section). Everything else sits under "More settings" as a list of summary rows ("Display — Gender coding on, except in Studio. Resonance in Hz.") that open in place; an opened row becomes a plain section heading, so there is never a card inside a card. The last two rows are Help and Benchmarks; the desktop Settings index lists the same two, and the app has no footer (Sophie, 2026-10-24 on #899). The jump-chip row was removed.

## More settings (as built, #1083 item 9)
- **Sections**, in this order: Display, Analysis defaults, Storage and backup, Analysis runtime, Remote access, Layout and setup, then the Help and Benchmarks rows. A section that does not apply to the build is hidden, with its index entry: Storage and backup and Analysis runtime are the browser version's (the installed app's backup export has no Settings control yet, so it has no Storage and backup section); Remote access and Benchmarks are the installed app's. Figma's single "Storage and runtime" row is two sections (#909 fix).
- **Where the older sections went:** Transcription (Whisper backend and model) and Speaker references are groups inside Analysis defaults, shown in the installed app only. The practice reminder and the layout reset are in Layout and setup. "Run first-time setup again" joins Layout and setup with the first run (S4).
- **Phone:** each section is a Summary row, closed on every visit: the section title, one sentence naming its current values, and a chevron-down, on a card at least 44 px tall. Pressing it opens the section under it, and the row becomes the plain heading (no card edge, no sentence, the chevron turned up); pressing the heading closes the section again. Help and Benchmarks are the same rows with a chevron-right that lead away (the guide in a new tab). The sentences: Display "Gender coding on, except in Studio. Resonance in Hz." (a page counts as an exception only when its own setting differs from the global one); Analysis defaults "Standard for new recordings." or the values that differ from a fresh install ("Pitch range 90–450 Hz. Formant mode Whole recording. Sibilant analysis Off."); Storage and backup "204 MB used. Not yet protected from clean-up." plus any stored files without an entry; Analysis runtime "Downloaded, 25 MB on this device." or "Not downloaded yet; it downloads the first time you analyze."; Remote access whether the server needs a key and whether this device holds one; Layout and setup "Every page uses its standard layout." or "Home and Practice use your own order."; Help "Recording tips, what each measurement means, and your data."
- **Desktop:** a 200 px index column, sticky, beside the sections, which are all open under plain headings. Its entries are Profile and bands plus the sections the build has, then Help and Benchmarks. A section entry is a button that scrolls its section into view and marks itself current (`aria-current`), because the app's routes are hashes and an in-page anchor would leave Settings; Help and Benchmarks are links. The current entry follows presses only, never the scroll position.
- **Loading:** until the first load finishes, the page outline (`page-outline.ts`, the box outline Home and Practice show) stands in for Settings, then the page appears laid out once. The library's Skeleton (`.va-skeleton`) has not shipped; Settings moves to it when it does.
- **Offline (browser version):** the app-level offline notice applies (SYSTEM-STATES.md); within Settings, the Help row reads "The user guide opens once you're back online." and the Analysis runtime row adds "Downloads wait for a connection." while the runtime is not downloaded.
- **Save errors:** each control saves and fails on its own, beside the control (Save model above). Restoring the layouts says "Didn't save · Retry" with "Your layouts are unchanged."
- **Controls not redesigned yet:** the gender-coding switch, the resonance-unit and timeline segments, the reminder's day and time inputs, the access-key field and the reference form keep their current controls until the Switch, Segmented control and text Field ship. The analysis defaults use the Select and number Field; the pitch range is two Fields ("Pitch floor", "Pitch ceiling") whose error shows under the field you changed.

## Display
- One switch for gender coding everywhere. Settings holds the default and lists Home, Studio and Practice with the same switch. A page that differs says so and offers "Follow the setting above"; the global switch no longer silently clears page overrides. Practice is off unless turned on there.
- Gender coding is off by default.
- Resonance unit Hz | cm, timeline opens at Phrase | Full recording, appearance System | Dark | Light.

## Copy rules applied
Every help line is one sentence a non-specialist understands; system words ("surface", "formant dispersion", "population ranges", "Spectral and sibilants", "/s/") were replaced. Citations, environment variables, CLI flags and raw model names stay in the docs. Whisper models get friendly names with their size (Fastest 75 MB, Quick 142 MB, Balanced 466 MB, Most accurate 1.5 GB).

## Open questions for implementation
- Restore undo (answered for the installed build, #1126): the restore records the ids of the sessions, analyses and practice records it added, the name and creation time of each speaker reference it added, and the text `preferences.json` and `config.toml` had before it, in `last-restore.json` in the data folder. `POST /api/v1/backup/restore/undo` removes those items and writes the two files back; the journal also holds the text the restore left in each file, and undo keeps a file that changed after the restore and names it in `kept`. `?dry_run=true` returns what the Confirm sheet lists: counts `added` and `skipped`, and the `replaced` preference sections and settings. The restore never replaces a recording, and only preferences and settings are replaced.
- The supported limits for the pitch search range aren't in the docs; only an empty field and a ceiling at or below the floor are flagged for now.

## Icons added beyond the Session 0 fourteen (all Lucide; the full set is in DESIGN.md §5)
check, x, loader-circle, chevron-down, lock, laptop, folder, database, smartphone, info.
