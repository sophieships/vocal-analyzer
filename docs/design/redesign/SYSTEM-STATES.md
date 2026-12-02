# Vocal Analyzer — system states (Session 5)

The canvas "Vocal Analyzer — system states" draws every moment below at phone (390) and desktop (1280), dark and light. This file holds the rules behind it, for the implementation session. Everything is built from Session 0 components: Notice, Undo bar, Confirm sheet, Explain sheet, Empty state, List row, Band-scale, Tab bar, Header. Revision 1 (same day) applies the critique at the end, and aligns with Home design, Practice and Settings and first run.

## 1. One family, three patterns
- **Notice: one anatomy.**
  - Parts, in order: icon · title · caption · optional body · actions.
  - The icon names the kind, never the subject: progress = arc, warning = triangle-alert, error = circle-x, offline = wifi-off, finished = check (text.2, never green). A mic, download or plug icon never stands in for the kind.
  - The body is one of: a progress bar (only when there is a number), a short list (grouped warnings, what works offline) or a player (a recovered take).
  - At most two actions, the recovering one first.
  - Desktop puts the actions in the end column. A phone always puts them under the text, left-aligned.
- **Undo bar** whenever the person's own things are removed: recordings, takes, recovered takes, references, stray files, layouts. It acts at once, and the bar takes the removed thing's place for 8 s. Deletion is deferred until the bar ends, which is what makes undo possible even for audio that was never saved.
  - One bar at a time: a second removal commits the first.
  - The timer pauses while the bar has focus or hover.
  - Leaving the screen commits the deletion.
  - Deleting the open recording from inside a phone reading returns to the list, with the bar in that row's place.
- **Confirm sheet** only for actions that aren't deleting the person's data but change what the app can do or overwrite a lot: removing the analyzer, restoring a backup (agreed with Settings). It names exactly what is lost. Both buttons are secondary, "Keep it" comes first, and nothing is red.
- **Sheet / dialog** for decisions the person started: analyzer download consent, the explain sheet, the delete prompt. Bottom sheet on phones; a dialog (or anchored popover for explain) on desktop. Token `--scrim`: rgba(8,8,12,.55) dark, rgba(27,26,33,.35) light (the same values as Practice).
  - Tab wraps in both directions inside the sheet. Escape or a tap on the backdrop closes it and returns focus to the opener. Navigation cancels the sheets open when it starts and gives focus to the destination when its controls are ready. A reading that is already rendered takes focus as soon as it is shown again. A page notice or Undo bar shown while a sheet is open moves into the topmost sheet, then returns to its place in the page's notice order. Dismissing a focused notice returns focus to the control the sheet focused when it opened. An anchored sheet falls back to the bottom when its content grows beyond the available space. Opening a sheet clears the file-drop overlay, and the sheet blocks file drops while open.

## 2. Where notices go, and how they stack
- **About the open thing** (the reading in Recordings, the Practice take): top of the content column.
  - Recordings keeps one notice per subject in its slot (`#studio-notices`): skipped files, the followed job (analyzing, failed or stopped) or the analyzer download, and the open reading (did not open, offline, a missing part). A failed job the page is following is an error notice "Couldn't finish take.wav" with Try again and Delete, since its row may not be on screen. The Recordings stack shows at most three notices, so it does not fold them.
- **About one item in a list:** in that item's row, failure included (decided for Home's list on 2026-10-24; the Recordings library keeps it).
  - Queued: a chip, and "Waits for 1 other" while another of the page's jobs runs ahead.
  - Uploading or analyzing: a progress bar in the band-scale slot (under the caption on phones) with Cancel.
  - Cancelled: the caption "Not analyzed" with a quiet Analyze.
  - Failed: an error chip "Couldn't finish", a caption naming the condition, and Try again. There is no separate error notice above the list.
- **About the app** (offline, connection, server, access key): top of whichever surface is showing.
  - App errors, including problems reported by Recordings, share one dismissible notice in the app shell above the views. It stays visible when navigating between views. When an app error appears with a sheet open, its Dismiss button takes focus inside the sheet. Each new app error replaces the previous one. An unexpected failure shows its error code. Work canceled by the app does not open a notice.
- **One notice per subject.** A recording's lifecycle updates one notice in place: queued → uploading → analyzing (phase, step n of 4) → finished, failed or cancelled. A batch upload is one notice ("Analyzing 3 recordings — 1 done, 1 measuring resonance, 1 waiting").
- **Order:** errors first, then progress, then warnings, newest first within each kind. At most two show on a phone and three on desktop; the rest fold into "Show N more updates".
- **Finished** needs no notice where the result is visible: the row flips to its value, and the skeleton fills in. Practice's saved take is one notice at the top of its content column: the progress notice "Analyzing your take", its caption the step ("Transcribing, step 2 of 4"; queued and the browser's loading are step 1, transcribing 2, analyzing 3, done 4), its bar the job's fraction, and Open in Recordings, which opens the take's panel there (Recordings reading, Reading); the failed and warning notices' Open in Recordings opens it too. It becomes the saved take's card, the finished notice "The full reading is ready" with the take's Resonance (F1–F3), its player, Open in Recordings and Dismiss (Practice resonance, The saved take's card). A failure is the error notice "The full analysis failed" / "Your practice summary is saved."; a status it cannot read after the event stream ends is the warning "Couldn't check the full analysis", and a job that is gone the warning "The full analysis is no longer available". Each has Dismiss, stays until dismissed or until Start, and never takes focus. A newer Save replaces it.
- **Warnings after loading are grouped** ("Two parts of this reading are missing", with one line per part). Retry sits on the notice.
- **After Save in the browser**, Practice puts the saved take's notice in place of the live gauges. "Analyzing your take" shows the job's step and progress with Open in Recordings. Start and its Space shortcut wait through analysis and until Practice opens the reading. The notice becomes the saved take's card in the gauge area. If the analysis fails, the error names the condition and offers Try again when the saved recording can be analyzed again. If Practice cannot check the job or open the reading, Try again repeats that step. Start is available once the reading or error shows. Try again brings back progress in the same place. Dismiss or Start returns the gauge area to live feedback.
- Progress bars move only when the number moves. Nothing breathes.

## 3. Copy rules for states
- Title: what happened, in the person's terms. Caption: what it means for them, what is kept, and what to do. Never apologize.
- Errors name the actual condition the system reported ("The file seems cut short"), never a guess list ("may be shorter than a second, or…"), and never a trait of the voice.
- An error's action must be able to help: no Retry where retrying can't succeed. Point to the fix instead ("Open Remote access").
- Denied microphone permission is a **warning**, not an error: it's the person's choice, not a malfunction. Red is for things that broke: a mic disconnecting mid-take, the server being unreachable, a key refused, a download stopped.

## 4. Specific moments
- **Analyzer consent (browser build):**
  - Asked by the actions that need the analyzer: opening a saved reading, adding a file in Recordings, Save in Practice's recap, Save and analyze in take recovery, and Download the analyzer under Practice's exercise picker. A live take needs no analyzer, so Start never asks and Practice works before the download.
  - The sheet (a centered dialog from 640 px): "Download the analyzer to this browser?" ("to this browser" keeps it apart from installing Vocal Analyzer on the computer), with facts for Size (the bytes the connection transfers, compressed as the host sends them, "16 MB; updates download only the parts that change"), Kept ("In this browser, for later visits and offline use, until this site's data is cleared"), Privacy and For ("Analyzing the takes you save and the files you add"). Buttons: "Download and continue" / "Not now". One question at a time: a second surface that needs the analyzer while the sheet or its download is open waits on the same answer. If the person leaves before a reading’s consent sheet opens, it waits for that reading to return to the screen.
  - After consent the sheet becomes a progress notice ("Downloading the analyzer", "5.0 of 16 MB") on the surface that asked, and the waiting job continues once the download ends. Recordings analyses automatically; Practice saves the take its Save asked for, even if the person has left Practice, and Save and Discard wait until then.
  - After "Not now", a saved reading shows the warning "This reading opens with the analyzer" with Download and open, and Play and Download for the recording. Deleting it still works from the library. In Practice the recap stays as it was, with Save focused, and the next Save asks again. Leaving Practice before consent drops the question, including while the app reads the download size.
  - Opening Practice never asks. An exercise list built from saved recordings waits for the download, with free practice until then. In the place of today's session entry the picker shows "Exercises and today's session come from your recordings and need the analyzer." and a Secondary Dense "Download the analyzer". Not now returns focus to that button. When the list loads and today's session entry replaces the download button, the entry takes focus if the download button still held it. If the download details can't be read, the picker announces "Couldn't check the analyzer:" and the reason in its caption. A list Practice already showed stays when a later reload finds no analyzer.
  - If loading exercises fails with the analyzer installed, the picker shows "Couldn't load exercises." and "Try again", which reloads the list.
  - If Practice cannot read the analyzer download details, "Couldn't check the analyzer:" and the reason show under Save, and Save remains available.
  - If the download fails: "The download stopped at 8.0 of 16 MB", "Check the connection, then try again.", with Try again (continues the download without asking again) and Not now (as above). A full browser shows "This browser has no room for the download. Free some space, then press Retry."
  - A device where an earlier release's analyzer finished downloading agreed with that download, so nothing asks again. When the app opens it downloads this release's analyzer, copying the files that did not change, then removes the earlier one; an action that needs the analyzer before that finishes shows the progress notice without the sheet. Remove in Settings takes the agreement with it.
- **Take recovery:**
  - A warning notice at the top of Practice. Its body is the take: play, a waveform, the duration and a download icon. Actions: Save and analyze / Discard.
  - Save and analyze asks for the analyzer first where it is not downloaded (Analyzer consent above). Not now gives the row back with Save and analyze focused; after Download and continue the download's notice stands above the take's, and the take is saved once it finishes.
  - Discard acts at once with undo. No question first.
  - After download, the notice reads "Downloaded, not saved here" with Save and analyze / Remove from this browser (also undo).
- **Microphone:**
  - While the browser has not decided, Start opens the browser's own prompt directly. A progress notice, "Waiting for your browser", shows while the prompt is up. Its caption is "Choose Allow in its prompt to start.", then "After you allow it, Practice turns the microphone on to show your level whenever Practice is on screen between takes. It records from Start until you press Stop, the take reaches its length limit or you leave the tab.", then where the voice goes for this build and page host (Voice and copy "Where audio goes"). Focus moves to the notice and back to Start when it goes.
  - Denied: a warning plus a recovery page in place of the gauge, with browser-specific steps, Try again and "Add a recording instead".
  - No microphone: a warning, a picker reading "No microphone", and Try again on the circle, the same as Denied.
  - Disconnected mid-take: an error notice says what happened and what is kept, and takes focus. On a phone, the choice sits in Practice's action bar (Discard / Review the take) in place of the tab bar; on desktop the two actions sit on the notice. The gauge dims at the last value. A hidden tab ends the take the same way with a warning notice.
  - No voice: a take that heard no voice keeps nothing and ends in a warning, "No voice was heard in this take", with Back to exercises; the circle reads Try again.
- **Offline (browser build):** "You're offline" appears once, listing what still works (Practice, analyzing, Recordings, Progress, Settings, backups) and what waits (updates, Read more links). After "Got it", an "Offline" chip stays in the header and reopens the notice. With no analyzer downloaded yet, uploads queue as "waits for a connection".
- **Server unreachable (installed build):** an error notice that retries itself every few seconds and has a "Try now" button. The last-loaded view stays readable at reduced opacity, and actions that need the server say so ("Upload — needs the server"). A refused access key is its own error: "Your access key wasn't accepted", with Open Remote access.
- **Destructive actions:**
  - Undo for: delete recording, delete practice take, discard or remove a recovered take, remove an earlier analyzer, **Reset to the standard gauges** (Practice layout; Practice is the only page with a layout), delete a speaker reference, delete stray files.
  - Confirm sheet for: remove the current analyzer, restore a backup (followed by an undo, Settings and first run), and discard a recap's take that was never saved or downloaded ("Keep it" / "Discard the take"; Practice decision 11). The take's audio exists nowhere else, so it asks first.
  - A recording is deleted from its row in the Recordings list (Recordings library); a Practice take's delete takes its practice record too.
- **Empty states** sit where the content will be.
  - Progress with nothing analyzed: "Your trend starts with your first recording", with Open Practice.
  - Library: one Upload action.
  - Practice history: no button, because Start is already there.
  - Speaker references: say what a reference is for, then one action.

## 5. Shell
Revised 29 Oct 2026 with the UI overhaul (App shell §6 is the shell's spec; this section keeps the rules that touch states).
- **Phone tab bar:** Practice · Recordings · Progress · Settings, four equal links; the center circle is gone. The phone header keeps the wordmark and the theme toggle only.
- **Start lives in Practice.** Practice's transport holds Start, in the page at Idle; from Start until the recap resolves the transport takes the tab bar's place, with the 72 px Stop while running. The microphone opens only from Practice, after Start, so it never opens from a page that isn't showing the gauge.
- **Practice one tap away:** from every page's tab bar, including Recordings' reading sub-page and Settings sub-pages. It isn't while a sheet is open (one tap on the scrim closes it), while a take runs (you're in Practice), or during a recap or interruption (Practice's action bar). First run has no tab bar, and its last step offers Practice live.
- **Top bar:** at rest it shows the wordmark and the theme toggle. Scrolled, it collapses to 48 px with the page name on `--surface-1` (a surface step, not a rule). While a take runs, it reduces to the exercise and feedback chips. On a sub-page it shows Back: a chevron with the parent's name, the sub-page's title and at most two trailing actions (App shell §6).
- **640 px and wider:** the sidebar replaces the header. It collapses to its icons while a take is in progress, from Start until the recap is saved or discarded, and expands again after. The Offline chip sits in its foot before the theme toggle.

## 6. Explain sheet: filled examples
- **Pitch** (externally anchored, first step filled): an uncertain-pitch condition. Actions: Read more, and the Pitch search range setting.
- **Resonance** (continuity-tested): a unit line saying cm is the same measurement and runs the other way (1227 Hz ≈ 14.3 cm; 1175–1300 Hz ≈ 14.9–13.5 cm), and a background-noise condition. Action: Show in cm.
- **Voice quality, estimated (CAPE-V)** (experimental): four ratings, each drawn as a dot with its ± typical-error span on a 0–100 rail in neutral ink (no metric hue, since it's not a headline metric). Copy says "not a gender score, and not a diagnosis", plus a short-recording condition.

## 7. Critique (revision 1)
- *Do all notices share one anatomy?* Not at first:
  - Icons mixed kind and subject (mic, download).
  - Phone actions sat sometimes at the end and sometimes underneath.
  - The finished notice had an empty icon slot.
  - The recovered take was a card with three actions.
  - Fixed: the icon is always the kind, phone actions are always underneath, "finished" uses check, and the recovered take is a warning notice with the player as its body (Download moved into the player, so it has two actions).
- *Does every error say what happened and what to do, without apologizing?* No apologies anywhere, but two errors failed:
  - "Couldn't analyze… it may be shorter than a second, or in a format…" guessed and offered a Retry that couldn't help. It's now a row-level failure naming the reported condition, with an action that can work.
  - The stacking example's error said only "The file is still in your library". It's now an access-key error that points to the fix.
- *Is undo available wherever something is deleted?* A recovered take uses undo. The recap's never-saved take asks first through the Confirm sheet. **Reset to the standard gauges** has undo. The other confirms are removing the analyzer and restoring a backup.
- *Does the phone shell keep Practice one tap away from everywhere?* From every page, yes. The deliberate exceptions are listed in §5. The circle's Start behavior joined Practice's decision to the shell; since 29 Oct 2026 the circle is gone and Start is Practice's own (§5).

## 8. Open items
- The brand icon file (assets/Brand) couldn't be read from the system. The canvas uses a stand-in drawn from the README's description.
- Resolved: the icons from every session are one list of 38 in Design system §5, the same as the Figma library's Icons page.
- Practice's own interruption notices should use the kind icons above (not mic-off or plug in the icon slot), so every notice matches.
