# Vocal Analyzer — system states (Session 5)

The canvas "Vocal Analyzer — system states" draws every moment below at phone (390) and desktop (1280), dark and light. This file holds the rules behind it, for the implementation session. Everything is built from Session 0 components: Notice, UndoBar, ConfirmSheet, ExplainSheet, EmptyState, ListRow, BandScale, TabBar, Header. Revision 1 (same day) applies the critique at the end, and aligns with `HOME.md`, `PRACTICE.md` and `SETTINGS.md`.

## 1. One family, three patterns
- **Notice: one anatomy.**
  - Parts, in order: icon · title · caption · optional body · actions.
  - The icon names the kind, never the subject: progress = arc, warning = triangle-alert, error = circle-x, offline = wifi-off, finished = check (text.2, never green). A mic, download or plug icon never stands in for the kind.
  - The body is one of: a progress bar (only when there is a number), a short list (grouped warnings, what works offline) or a player (a recovered take).
  - At most two actions, the recovering one first.
  - Desktop puts the actions in the end column. A phone always puts them under the text, left-aligned.
- **UndoBar** whenever the person's own things are removed: recordings, takes, recovered takes, references, stray files, layouts. It acts at once, and the bar takes the removed thing's place for 8 s. Deletion is deferred until the bar ends, which is what makes undo possible even for audio that was never saved.
  - One bar at a time: a second removal commits the first.
  - The timer pauses while the bar has focus or hover.
  - Leaving the screen commits the deletion.
  - Deleting the open recording from inside a phone reading returns to the list, with the bar in that row's place.
- **ConfirmSheet** only for actions that aren't deleting the person's data but change what the app can do or overwrite a lot: removing the analysis runtime, restoring a backup (agreed with Settings). It names exactly what is lost. Both buttons are secondary, "Keep it" comes first, and nothing is red.
- **Sheet / dialog** for decisions the person started: runtime download consent, the microphone pre-prompt, the explain sheet, the ⋯ menu. Bottom sheet on phones; a dialog (or anchored popover for explain and menus) on desktop. Token `--scrim`: rgba(8,8,12,.55) dark, rgba(27,26,33,.35) light (the same values as Practice).

## 2. Where notices go, and how they stack
- **About the open thing** (the Studio reading, the Practice take): top of the content column.
  - Studio keeps one notice per subject in its slot (`#studio-notices`): the app (a problem such as a failed delete, with Dismiss), the followed job (analyzing, failed or stopped), the open reading (did not open, offline, a missing part) and the analyzer download while no job is followed. A failed job the page is following is an error notice "Couldn't finish take.wav" with Try again and Delete, since its row may not be on screen. Studio shows at most three notices, so it does not fold them.
- **About one item in a list:** in that item's row, failure included (as Home decided).
  - Queued: a chip, and "Waits for 1 other" while another of the page's jobs runs ahead.
  - Uploading or analyzing: a progress bar in the band-scale slot (under the caption on phones) with Cancel.
  - Cancelled: the caption "Not analyzed" with a quiet Analyze.
  - Failed: an error chip "Couldn't finish", a caption naming the condition, and Try again. There is no separate error notice above the list.
- **About the app** (offline, connection, server, access key): top of whichever surface is showing.
- **One notice per subject.** A recording's lifecycle updates one notice in place: queued → uploading → analyzing (phase, step n of 4) → finished, failed or cancelled. A batch upload is one notice ("Analyzing 3 recordings — 1 done, 1 measuring resonance, 1 waiting").
- **Order:** errors first, then progress, then warnings, newest first within each kind. At most two show on a phone and three on desktop; the rest fold into "Show N more updates".
- **Finished** needs no notice where the result is visible: the row flips to its value, and the skeleton fills in. Practice's saved note turns into a finished notice, "The full reading is ready", with Open.
- **Warnings after loading are grouped** ("Two parts of this reading are missing", with one line per part). Retry sits on the notice.
- Progress bars move only when the number moves. Nothing breathes.

## 3. Copy rules for states
- Title: what happened, in the person's terms. Caption: what it means for them, what is kept, and what to do. Never apologise.
- Errors name the actual condition the system reported ("The file seems cut short"), never a guess list ("may be shorter than a second, or…"), and never a trait of the voice.
- An error's action must be able to help: no Retry where retrying can't succeed. Point to the fix instead ("Open Remote access").
- Denied microphone permission is a **warning**, not an error: it's the person's choice, not a malfunction. Red is for things that broke: a mic disconnecting mid-take, the server being unreachable, a key refused, a download stopped.

## 4. Specific moments
- **Runtime consent (browser build):**
  - The sheet: "Download the analyzer once?", with facts for Size (the release's size, "42 MB, once"), Kept, Privacy and For. Buttons: "Download and continue" / "Not now". One question at a time: a second surface that needs the analyzer while the sheet or its download is open waits on the same answer.
  - After consent the sheet becomes a progress notice ("Downloading the analyzer", "5.0 of 42 MB") on the surface that asked, and the waiting job continues once the download ends. Studio analyses automatically; Practice returns to Ready and doesn't start the mic by itself.
  - After "Not now", a saved reading shows the warning "This reading opens with the analyzer" with Download and open, and Play and Download for the recording. Deleting it still works from the library. Practice asks again on the next Start. Opening Practice never asks: an exercise list built from saved recordings waits for the download, with free practice until then.
  - If the download fails: "The download stopped at 18 of 42 MB", "Check the connection, then try again.", with Try again (continues the download without asking again) and Not now (as above).
- **Take recovery:**
  - A warning notice at the top of Practice. Its body is the take: play, a waveform, the duration and a download icon. Actions: Save and analyze / Discard.
  - Discard acts at once with undo. No question first.
  - After download, the notice reads "Downloaded, not saved here" with Save and analyze / Remove from this browser (also undo).
  - Home shows a pointer notice with Review it.
- **Microphone:**
  - A pre-prompt sheet before the browser's prompt, shown while the browser has not decided, then a progress notice, "Waiting for your browser", while the prompt is up. Focus moves to the notice and back to Start when it goes.
  - Denied: a warning plus a recovery page in place of the gauge, with browser-specific steps, Try again and "Upload a recording instead".
  - No microphone: a warning, a picker reading "No microphone", and Try again on the circle, the same as Denied.
  - Disconnected mid-take: an error notice says what happened and what is kept, and takes focus. On a phone, the choice sits in Practice's action bar (Discard / Review the take) in place of the tab bar; on desktop the two actions sit on the notice. The gauge dims at the last value. A hidden tab ends the take the same way with a warning notice.
  - No voice: a take that heard no voice keeps nothing and ends in a warning, "No voice was heard in this take", with Back to exercises; the circle reads Try again.
- **Offline (browser build):** "You're offline" appears once, listing what still works (Practice, analyzing, Home, Studio, Settings, backups) and what waits (updates, Read more links). After "Got it", an "Offline" chip stays in the header and reopens the notice. With no runtime downloaded yet, uploads queue as "waits for a connection".
- **Server unreachable (installed build):** an error notice that retries itself every few seconds and has a "Try now" button. The last-loaded view stays readable at reduced opacity, and actions that need the server say so ("Upload — needs the server"). A refused access key is its own error: "Your access key wasn't accepted", with Open Remote access.
- **Destructive actions:**
  - Undo for: delete recording, delete practice take, discard or remove a recovered take, remove an older runtime, reset one page's layout (per page, as Settings decided), delete a speaker reference.
  - ConfirmSheet for: remove the current runtime, restore a backup (followed by an undo, SETTINGS.md), and discard a recap's take that was never saved or downloaded ("Keep it" / "Discard the take"; PRACTICE.md decision 11). The take's audio exists nowhere else, so it asks first.
  - Delete lives in an always-visible ⋯ menu: an action sheet on phones, an anchored popover on desktop.
- **Empty states** sit where the content will be.
  - Home first visit (Home's copy): "Start with one short recording", with Record a reading / Upload a recording, and the bands drawn with no dot plus "Change profile".
  - Library: one Upload action.
  - Practice history: no button, because Start is already there.
  - Speaker references: say what a reference is for, then one action.

## 5. Shell
- **Phone tab bar** (changed from Session 0, per the Session 5 brief): Home · Studio · **centre circle** · Settings. Settings takes the whole right half, since it's the least-visited destination. The phone header keeps the wordmark and the theme toggle only.
- **The centre circle** (resolves Practice's open item):
  - On Home, Studio and Settings it reads Practice and opens Practice, ready but not recording.
  - On Practice the same circle reads Start and starts the take; it is Practice's only Start on a phone, and its accessible name is "Start". While Start is disabled (a take starting, stopping or waiting on its recap), it does nothing.
  - So a take is two taps from anywhere, in the same spot, and the mic never opens from a page that isn't showing the gauge.
  - While running, the circle becomes the 72 px Stop in the transport.
- **Practice one tap away:** from every page, yes — Studio's reading sub-page and Settings sub-pages keep the tab bar. It isn't while a sheet is open (one tap on the scrim closes it), while a take runs (you're in Practice), during a recap or interruption (Practice's action bar), or in Customize, which is a modal mode (Home's decision; Cancel or Esc is one tap). First run has no tab bar, and its last step offers Practise live.
- **Top bar:** at rest it shows the wordmark and the theme toggle. Scrolled, it collapses to 48 px with the page name on `--surface-1` (a surface step, not a rule). While a take runs, it reduces to the exercise and feedback chips. On a sub-page it shows Back: a chevron with the parent's name, the sub-page's title and at most two trailing actions (DESIGN-SHELL.md §6).
- **Customize** (aligned with Home): the entry is a quiet "Customize" at the end of the headline's subline row ("From reading-week-6.wav on 14 Oct."), and in the same place on the first visit. While Customize is open, Done sits in a row of its own above Home's content.
  - Phone: Reset top right, Cancel / Done replace the tab bar.
  - Desktop: nav dimmed, one toolbar card ("Customize Home — 4 of 10 blocks. Changes apply when you press Done.") with Reset / Cancel / Done.
  - Blocks: "Headline and standings" is pinned first. The others are What to do next, Trend and Recordings and practice, plus "Add extra metric". Each has a handle, Up/Down buttons and Hide, and every move is announced.
- **Desktop:** the header is unchanged from Session 0. The Offline chip sits before the theme toggle.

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
- *Does every error say what happened and what to do, without apologising?* No apologies anywhere, but two errors failed:
  - "Couldn't analyze… it may be shorter than a second, or in a format…" guessed and offered a Retry that couldn't help. It's now a row-level failure naming the reported condition, with an action that can work.
  - The stacking example's error said only "The file is still in your library". It's now an access-key error that points to the fix.
- *Is undo available wherever something is deleted?* A recovered take uses undo. The recap's never-saved take asks first through the ConfirmSheet (#1084). Layout reset is per page with undo. The other confirms are removing the runtime and restoring a backup.
- *Does the phone shell keep Practice one tap away from everywhere?* From every page, yes. The deliberate exceptions are listed in §5. The circle's Start behaviour now joins Practice's decision to the shell.

## 8. Open items
- The brand icon file (assets/Brand) couldn't be read from the system. The canvas uses a stand-in drawn from the README's description.
- Resolved: the icons from every session are one list of 38 in DESIGN.md §5, the same as the Figma library's Icons page.
- Practice's own interruption notices should use the kind icons above (not mic-off or plug in the icon slot), so every notice matches.
