# Reading states

States for a single recording's reading. Notices render in one slot at the top of the reading column (`#studio-notices`, beside the library rail from 1024 px), ordered per [System states §2](SYSTEM-STATES.md#2-notice-placement-and-stacking).

## Loading and active jobs

- **Loading:** Static skeleton matching the top of the reading (three standing rows and a chart), announced as `"Loading <name>"`, replaced when the reading arrives.
- **Analyzing (new upload / row retry / older-entry Re-analyze):** Progress Notice `"Analyzing <filename>"` with phase caption (`"Waiting for the analyzer to start…"`, `"Analyzing the recording…"`) and **Cancel** where supported (browser build). Closes any open reading while running; on completion opens `#recordings/<id>` with a new history entry so Back returns to the library.
- **Re-analyzing open reading:** Progress Notice `"Re-analyzing <name>"` above the open reading, which stays visible and playable while **Re-analyze** is disabled. On completion the new recording replaces the reading in place (`#recordings/<new id>`, no new history entry) and selects its row in the rail. Opening another recording or the library stops following the re-analysis, and the library lists its recording when it finishes.
- **Another page while a job runs:** The job is still followed, and returning to the library (an upload or a retry) or to the open reading (its re-analysis) before it ends shows its Notice again. The desktop library does not open its latest recording over a followed upload or retry. A job that ends while another page shows never changes the page, where a take may be recording; the finished recording is in the library on return, and the address of a re-analyzed recording opens the one that replaced it.
- **Pending Practice take:** See [Pending reading](PENDING-READING.md).

## Errors and empty states

- **Failed followed job:** Error Notice `"Couldn't finish <filename>"` naming the condition and what is preserved, with **Try again** first (omitted when retrying cannot help) and Secondary **Delete** (deletes immediately behind the 8 s Undo bar). A user-canceled job displays warning `"Stopped analyzing <filename>"`. Focus moves to the first action when the previous focused control disappears.
- **Read failure / offline:** Error Notice `"Couldn't open <filename>"` with reason and **Try again**; when offline, offline Notice `"You're offline"` / `"<filename> opens when the connection is back."` with **Try again**.
- **Older analysis (unreadable schema):** Empty state `"Saved by an older version"` — `"This recording's analysis was saved by an older version of Vocal Analyzer and can't be shown."` (appending `"Its audio wasn't kept."` when audio is absent), with focused **Delete recording**. Ask for confirmation before deleting a reference recording. For other recordings offer the 8 s Undo bar. Attempting to compare it shows app notice `"Couldn't open the comparison"`.
- **Missing ID:** Empty state `"This recording isn't in your library"` — `"Its link names a recording that isn't saved here."` with focused **Recordings** action.

## Deleting and partial data

- **Delete behavior:** The reading itself has no Delete control (except the failed-job notice and Older-analysis empty state above). Deleting the open recording from its rail row uses Confirm delete ([Recordings library](LIBRARY.md)), closes the reading, opens the next latest recording on desktop (≥ 1024 px), and discards any in-flight re-analysis of that recording.
- **Post-load warnings:** Grouped into one warning Notice at the top (`"Part of this reading is missing"` / `"Two parts of this reading are missing"`, one line per missing part).
- **No audio:** Player displays `"No audio"` in place of times; Play, Loop phrase, `1×`, and Re-analyze are disabled; the rest of the reading remains complete.
- **Low confidence:** Any metric whose `extras.confidence` is `low` renders a hollow dot (and shaded plausible span once the analyzer reports per-metric intervals), hedged status phrasing (`"near your band, about 15 Hz under"`, Design system §4), a `"Lower confidence"` chip, and matching warning reasons under `"In this recording"` in the explain sheet. For a narrowband recording, the Resonance sheet explains that missing high frequencies can make resonance less reliable.
