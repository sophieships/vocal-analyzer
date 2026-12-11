# Transcript editing

Specification for editing a reading's transcript in place. The user's corrections form an **edited transcript** (`GLOSSARY.md`) stored alongside Whisper's original words and usable as an input to re-analysis ([ADR 0004](../../adr/0004-provenance-stamp.md); forced alignment of edited words is not yet implemented).

## Pointer and touch editing

- **Desktop (fine pointer):** Clicking a word seeks playback to it and opens its row as borderless inline text with the caret at the clicked character (`caretPositionFromPoint` / `caretRangeFromPoint`, falling back to word end). Hovering words shows the text cursor; `"No words"` rows open empty.
  - `Enter` saves the row and opens the next row with the caret at its start (exits on the last row).
  - `Escape` saves and exits with focus on the row's timestamp so `Space` plays or pauses.
  - Clicking outside saves and exits; unchanged rows send no request.
  - `Tab` focuses words; `Enter` opens the row at its end.
  - Caption instruction (shown once): `"Click a word to play from it or correct it."`
- **Touch (coarse pointer):** Tapping a word seeks playback without opening the keyboard. Pressing **Edit** in the Transcript header converts every row into a tappable text field (playing nothing) and switches the button to Primary **Done** (which saves the open row and exits editing). While editing, the Transcript header sticks beneath the app header, all rows expand, the timeline does not dock, and the caption reads `"Tap the words to correct them."`

## Saving and timing

- Each save sends the complete ordered transcript with each word's row span (`PUT /api/v1/sessions/{id}/transcript`). Unchanged words retain Whisper timestamps; edited words share the span of the words they replace; words typed into a `"No words"` row share that row's span.
- Rows keep typed text while navigating row to row; once all rows close and saves settle, transcript rows, the timeline words lane, and Cursor readout all display the stored edited words (even before re-analysis).
- Failed saves announce `"Couldn't save your words"`, preserve typed text, retry on the next save, and attempt one final save on leaving the reading.

## Visual cues and Whisper restoration

- **Edited words:** Words differing from Whisper carry a dotted `text.2` underline. Hovering, focusing, or (outside touch editing) tapping opens a popover (`"Whisper heard: …"` over the row's midpoint-to-midpoint reach, plus Quiet **Restore this phrase** with `rotate-ccw`). `Escape` closes the popover. Deleting a word or whole row marks the nearest row as edited even with no underlined word. The caption appends `"You edited N."`
- **Toggle original words:** Quiet **Show Whisper's words** in the Transcript header displays Whisper's words read-only (caption appends `"Showing Whisper's words."`) and toggles to **Show your words**.
- **Low-probability words:** Unedited Whisper words with probability < 0.5 carry a wavy `text.3` underline (omitted on edited words or transcripts saved before probabilities existed).
- **Joined tokens (`joins_previous`):** Whisper tokens emitted without a leading space (such as `" P"` + `".D.,"`) render, edit, display in `"Whisper heard"`, and save as a single joined word without splitting rows.

## Re-analyzing with edited words

- Whenever saved edits differ from the words used by the current analysis, the Transcript header shows Secondary **Re-analyze with your words** (`rotate-ccw`) and hides the reading header's **Re-analyze** button. It never runs automatically; edits persist across navigation.
- Both **Re-analyze with your words** and (after use) the header's **Re-analyze** run with `transcript_source=edited` while edits differ from Whisper, replacing the recording on completion. Both save any open row first (aborting if save fails) and make rows read-only until the replacement reading opens (restoring editability on failure or declined download). An older library row's **Re-analyze** still uses Whisper's words.

## Browser version

- The browser version has no built-in transcription; editable transcripts arrive via recordings restored from an installed-app backup.
- Word timing runs inside the browser's analyzer. Opening a saved reading normally requires the analyzer already ([System states §4](SYSTEM-STATES.md#4-specific-flows)); if the analyzer was removed afterward, the first click on transcript words opens the analyzer download consent sheet (**Not now** leaves words untouched; **Download and continue** shows the download progress notice and opens the row once installed).
