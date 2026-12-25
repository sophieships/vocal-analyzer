# Recordings library (`#recordings`)

Specification for the Recordings list, grouping, search, filter, Select mode, deletion, job rows, and sample recording. Component anatomy lives in [Recordings components](RECORDINGS-COMPONENTS.md); the open reading lives in [Recordings reading](STUDIO.md) and [Reading states](READING-STATES.md).

## Routes and responsive layout

- `#recordings` shows the library (full width below 1024 px). `#recordings/<id>` opens a reading (`#studio` and `#analyze` redirect to `#recordings` preserving arguments).
- **Below 1024 px:** Library and reading are separate screens. Opening `#recordings` does not auto-open a recording. Phone Back returns to the library at its previous scroll position with focus on the opened row (re-applying scroll for up to 3 s if rows are still laying out, stopping on user scroll). Pressing **Recordings** in the tab bar or the sidebar opens the library at its top instead, and its rail too ([App shell](DESIGN-SHELL.md)).
- **From 1024 px:** The library renders as a sticky 330 px scrollable rail beside the reading (40 px gap; reading takes the remaining column width). Opening `#recordings` with nothing selected automatically opens the latest recording via `history.replaceState` when the library has a recording, including offline. The open row carries `aria-current="page"` and a 2 px outline.

## Header, grouping, search, and filter

- **Header:** Title `"Recordings"` and Primary Dense **Add recording** (accepts multiple files; desktop drag-and-drop anywhere on Recordings does the same, ignored while a sheet is open). Adding a batch keeps any open reading open and tracks the batch in one summary. In Select mode, the header becomes `"Select recordings"` with Quiet **Cancel**, hiding Add recording, search, and filter.
- **Grouping:** Newest first by ISO week (Monday start) for recent recordings (`"This week Oct 12–18"`, `"Last week Oct 5–11"`, `"Oct 27–Nov 2"` across month boundaries), then by month (`"September"`, adding the year outside the current year such as `"December 2025"`). Uploading and analyzing rows appear at the top of `"This week"`.
- **Search and filter:** Search over names, file names and the dates the rows show (`placeholder="Search names or dates"`, accessible name `"Search recordings"`) beside Secondary **Select**, plus a single filter (`All` / `Recordings` / `Practice`). A name matches on any part of it. A date matches when every word is a month from its third letter on (`"mar"`, `"March"`), a day beside a month (`"Mar 14"`) or a year (`"December 2025"`, `"2025"`); fewer letters or a day alone search names only, so a short search is not flooded with dates. Rows found by name and by date show together in the usual groups.

## Rows and Select mode

- **Recording rows:** Display name (wraps when long), caption (`"Oct 15, 0:24"`; adds time of day only when another recording shares the day, e.g., `"Jul 17, 7:42 pm, 4:11"`), median pitch in status ink over an inline band-scale, and an always-visible 44 px trash icon (`"Delete <name>"`). Recordings saved by an unreadable older schema add `"Older analysis"` to the caption and replace pitch with Secondary Dense **Re-analyze**.
- A low-confidence pitch reading keeps its number and uses a hollow dot. Screen readers announce “lower confidence” and say “about” before a distance to the band.
- A saved recording with a readable analysis has a **More actions** menu beside the trash. **Set as reference** marks that recording with a **Reference** chip for the current goal. Each goal can have one reference. Choosing another recording moves the chip and keeps both recordings. **Remove as reference** clears it for this goal. The bundled sample cannot be a reference.
- **Select mode:** Pressing **Select** replaces the row actions with 24 px checkboxes (`role="checkbox"`; failed rows keep text and hide controls) and displays the Select bar (`"N selected"`, **Compare** enabled at exactly 2, **Delete** enabled at ≥ 1; replaces the tab bar on phones, floats at list bottom from 640 px). **Compare** opens `#recordings/<older>/vs/<newer>` and exits Select mode. **Cancel**, `Escape`, or leaving the page exits Select mode and returns focus to **Select**.

## Deletion (Confirm delete, no Undo bar)

- Deleting from the Recordings list (single row trash or Select bar **Delete**) always opens **Confirm delete** first (centered dialog ≥ 640 px, bottom sheet on phones; both **Cancel** and **Delete** are Secondary, **Cancel** focused), then deletes immediately with **no Undo bar**:
  - **Single recording:** `"Delete this recording?"` naming the recording and caption, `"Its audio and its reading are deleted. This can't be undone."` (failed analysis: `"Its file and its failed analysis are deleted. This can't be undone."`; Practice takes insert `"Its practice record goes too."` before the final sentence).
  - **Multiple recordings:** `"Delete N recordings?"` with count in words and date span (`"Seven recordings from July."`, `"Two recordings from Jul 3 to Oct 28."`, `"Three recordings from December 2025."`), noting any included Practice records.
- When any selected recording is a reference, warn that deleting it clears the reference for every goal that uses it. Clear those links when the deletion succeeds.
- Deleting a Practice take removes its practice record and local unsaved take first, then its analysis (so a failed analysis delete leaves the row retryable).
- Confirmed deletes execute immediately; a failure restores the row with an error notice (`"Couldn't delete <name>"`). Focus moves to the next row or to the Empty state's upload button. On the installed build while offline, trash buttons disable with `"Needs the server"`.

## In-flight and failed job rows

- **Uploading / Queued / Analyzing:** Uploading shows `"Uploading"` caption; Queued shows a chip and `"Waits for 1 other"` when queued behind another job; Analyzing shows phase text (`"Measuring resonance"`), progress bar + percentage in the band-scale slot, and quiet **Cancel** (browser build; installed server does not support job cancellation). Canceled rows show `"Not analyzed"` with quiet **Analyze**.
- **Failed:** Error chip `"Couldn't finish"`, one-line condition caption, **Try again**, and trash button. No separate error notice appears above the list unless a batch summary applies or a failed row is scrolled out of view (`"Couldn't finish <name>"`, **Show it**).
- **Saved Practice takes:** Appear as analyzing rows immediately on Save (named after the exercise, counted under `Practice` filter, opening [Pending reading](PENDING-READING.md) until finished). Library boot/refresh queries queued and running jobs and shares one event stream with Practice. If the event stream exhausts reconnects, the library polls job status once (≤ 10 s timeout) before marking the row `"Lost connection to the analyzer. Reload the page to see the result."`

## Empty, loading, and sample states

- **Loading:** Three Skeleton rows (`"Loading your recordings"`).
- **Empty:** `"No recordings yet"` with Primary **Add recording**, Secondary **Open sample recording**, and the privacy sentence from [Voice and copy](DESIGN-VOICE.md#where-audio-goes); header upload, search, and filter stay hidden.
- **Empty search/filter:** `"No recordings match “…”."` with **Clear**; `"No practice takes yet."` or `"No recordings outside Practice yet."`
- **Load failure:** Initial failure shows error Notice `"The library didn't load"` / `"Your recordings are still saved."` with **Try again**; subsequent refresh failures keep the loaded list visible. If the browser cannot load the goal profiles, Recordings still lists saved recordings without band statuses.
- **Sample recording:** Three CMU ARCTIC sentences (`slt`, 10.3 s) bundled via `make sample-recording` and presented against the feminine reference profile. Opens at `#recordings/sample` from Empty state or first run without microphone, upload, or analyzer download. Listed locally as `"Sample recording"` until deleted (touches no app storage, excluded from Progress, Practice, Settings, and backups; usable in Compare).
