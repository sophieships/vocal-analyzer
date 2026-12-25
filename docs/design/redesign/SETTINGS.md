# Settings and first run

Behavior and structure of Settings (`#settings`) and first-run onboarding. The wording lives in the code. A help line appears only where someone would otherwise choose wrongly or lose data.

## Save model

- Every control saves on commit: a switch, segment, radio or select on change; a band edge on drag end, 400 ms after the last arrow key, or on field change; the access key on field change. There is no Save button.
- Each control shows its own status beside it: saving, saved (clears after a few seconds), or failed with Retry. A failed save puts back the stored value and names what is still in effect.
- Invalid input does not save. The field keeps what was typed and gives the reason and the value in effect under it.
- A load that finishes while a control is saving leaves that control on the value being saved.

## Destructive actions

- **Undo bar, no confirmation:** resetting a band to its profile, deleting a speaker reference, resetting the Practice layout, deleting stray files and removing an earlier package. The page changes at once. The write is sent when the 8 s bar ends, when another such action takes the bar, or when the person leaves Settings or the page.
- **Confirm sheet, then undo:** restoring a backup.

## Targets

- The profile is a radio group of four. Until one is chosen, none is selected, the bands read as tracking only, and a line asks for a choice.
- Pitch, resonance and expressiveness each have a band editor: a scale with two handles (44 px hit area; arrow keys move one step, Shift ten) and two number fields. Saving keeps keyboard focus: Tab from an edited field reaches the next control, with a field's value selected. The scale is fixed: pitch 80–320 Hz, resonance 900–1500 Hz (11.5–19.5 cm when Display shows cm), expressiveness 0–10 ST.
- The last recording's value is drawn on the scale, with a sentence placing it against the band.
- A custom band shows the profile's band as an outline and offers a reset. A band narrower than one semitone saves and shows a note.
- Switching profile keeps custom bands on top of the new profile.
- Tracking only shows the three measurements on rails, without bands or editors.

## More settings

Sections, in order, and the build that has them:

| Section | Build | Holds |
| --- | --- | --- |
| Display | both | Resonance unit, where the timeline opens, appearance |
| Analysis defaults | both | Pitch range, formant mode, sibilant analysis, reading passage; installed app only: Transcription and Speaker references |
| Storage and backup | browser | Storage use and persistence, export and restore, stray files when there are any |
| Analyzer | browser | The optional speaker similarity model, and removal of packages from earlier releases |
| Remote access | installed | Access key |
| Layout and setup | both | Practice reminder, Practice layout reset |
| Help, Privacy | both | Links to the guide, in a new tab |
| Benchmarks | installed | Link to `#benchmarks` |

A section the build lacks is hidden together with its index entry.

- **Desktop:** every section is open beside a sticky 200 px index. A section entry scrolls to its section and is marked current; the mark follows presses only. From 1600 px the sections sit in two columns under Profile and bands, and each row keeps a 34rem text column.
- **Appearance** shares the header theme toggle's store, so each shows the other's change. System follows the device.
- **Transcription:** a backend that is not installed is disabled and marked. A saved backend that is no longer installed stays selected, with a warning. With no backend installed, a sentence replaces the controls. Word-gated sibilant analysis is offered only when a backend is installed or it is already the saved choice.
- **Speaker references:** without the speaker similarity package and model, a sentence replaces the form and enrolled references stay listed. The browser version hides the group while its capability report says no control can use a reference, and keeps stored references.
- **Reading passage:** Custom shows a text field of up to 500 characters. Blank text uses the standard passage. Choosing Standard keeps the custom text.

## Phone hierarchy

- Profile and bands is fully open. Every other section is a Summary row, closed on each visit, under a More settings heading.
- A Summary row is at least 44 px tall and shows the section title and, where the section has values to report, one sentence naming them. Analyzer, Help, Privacy and Benchmarks show the title alone.
- Pressing a row opens its section in place and turns the row into a plain heading; pressing it again closes the section. Help, Privacy and Benchmarks lead away.

## Loading, failure and offline

- A skeleton stands in for Settings until the saved values and the last recording have been read. Only the latest visit's load draws.
- If the recording lookup fails, the bands appear without the last recording.
- If the saved values cannot be read, a notice with Try again and the error code, when there is one, replaces every control, so no fallback value can be saved over a stored one.
- Offline, the Help and Privacy rows on a phone say when the guide can open again.

## Storage and backup

- While storage is not persistent, the page says the browser can delete recordings, and offers to request persistence where the browser supports it.
- Export includes a recording that has no reading. If a recording's audio is missing, export stops, names the recording and downloads nothing.
- Restore checks the chosen file first and writes nothing. The confirm sheet then lists what will be added, what is skipped as already here or deleted here, and which settings are replaced. Cancel has focus.
- After a restore, every surface reads the restored preferences and settings at once. The restore is already written when its undo bar shows, so the bar ending keeps it.
- Undo is accepted for 60 s after the restore, and the bar shows for 8 s of that. It removes what was added and puts back what was replaced, except a setting changed since the restore, which it keeps and names.
- A file that is not a backup, is damaged or does not fit changes nothing, and the page gives the reason.
- Archive validation, the restore journal, crash recovery and the full undo rules are in [`web/app/storage/BACKUP.md`](../../../web/app/storage/BACKUP.md).

## Analyzer

- The analyzer ships with the browser version. Only the speaker similarity model is installed separately: Install shows progress, can be canceled, and offers Retry after a failure unless the browser cannot run it.
- Packages from earlier releases can only be removed.

## First run

Four steps that cover the page, with Skip setup on the first three and a step indicator. Focus moves to each step's heading, and to the page that setup opens when it closes.

It opens when the app starts with no goal profile chosen, except in a browser that skipped it before, at `#recordings/sample`, and for someone still on the old feminine default, whom a notice in Recordings asks instead.

1. **Starting point.** The four profiles, each with its starting pitch band, and nothing chosen. Continue stays disabled until one is.
2. **How the band reads.** Two example recordings against the chosen pitch band, or one without a band for tracking only.
3. **Privacy.** Where audio goes for this build and host ([Voice and copy](DESIGN-VOICE.md#where-audio-goes)), with a link to the guide's privacy page. Continue saves the profile and marks it chosen; a failed save stays on this step with Retry.
4. **Where to start.** Practice, Recordings with its file picker open, or the sample recording.

Skip saves tracking only, remembers the skip in this browser and opens Practice. Settings can run setup again with the saved profile chosen; skipping then keeps the profile and returns to Settings.
