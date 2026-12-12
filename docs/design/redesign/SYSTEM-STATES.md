# System states

Rules for notices, undo bars, confirmation sheets, analyzer consent, microphone/offline/server states, empty states, and shell interactions across all surfaces.

## 1. Patterns

- **Notice anatomy:** Icon · title · caption · optional body (progress bar only when a numeric progress exists, short list, or recovered-take player) · at most two actions (recovering action first; end-aligned on desktop, left-aligned below text on phones).
  - Icons always indicate notice **kind**, never subject: progress = arc, warning = `triangle-alert`, error = `circle-x`, offline = `wifi-off`, finished = `check` (`text.2`, never green).
- **Undo bar:** Used for reversible removals (failed-job or empty-state delete, recovered take discard/remove, speaker reference delete, stray-file delete, older-analyzer removal, **Reset to the standard gauges**, Settings band reset). Acts immediately and holds the removed item's slot for 8 s (pausing on focus or hover; a second removal or leaving the screen commits the first).
- **Confirm sheet / dialog:** Used for actions that change app capability, overwrite settings, or permanently discard unsaved audio: removing the current analyzer, restoring a backup (followed by 8 s undo bar), discarding an unsaved/undownloaded Practice take (`"Keep it"` / `"Discard the take"`), and deleting from the Recordings list ([Confirm delete](RECORDINGS-COMPONENTS.md#confirm-delete), immediate with no undo bar). Both buttons are Secondary, the non-destructive action comes first and takes focus, and nothing is red.
- **Sheets and modals:** Bottom sheet on phones; dialog (or anchored popover for Explain, falling back to bottom when space runs out) on desktop over `--scrim` (`rgba(8,8,12,.55)` dark, `rgba(27,26,33,.35)` light). `Tab` wraps inside; `Escape` or backdrop click closes and restores focus to opener; navigation closes open sheets and blocks file drops while open. Notices or Undo bars triggered while a sheet is open mount inside the topmost sheet and return to the page when closed.

## 2. Notice placement and stacking

- **Surface-scoped (`#studio-notices`, Practice content top):** One notice per subject, updated in place through `queued → uploading → analyzing (step n of 4) → finished/failed/canceled`. Batch uploads collapse into one notice. Errors sort first, then progress, then warnings (newest first within kind; max 2 on phone, 3 on desktop before `"Show N more updates"`). Recordings caps at 3 without folding.
- **List-row status:** Individual recording upload, queue, progress, cancel (`"Not analyzed"` + **Analyze**), and failure (`"Couldn't finish"` + condition + **Try again**) live inside the row with no duplicate page notice unless scrolled out of view.
- **App-wide errors:** One dismissible notice in the shell above views (persists across navigation, replaces prior app error, shows error code on unexpected failures; app-initiated cancellations show no notice).
- **Saved Practice take:** Displays `"Analyzing your take"` (steps 1–4, **Open in Recordings**), replacing the live gauge area in the browser build while Start waits. Transitions to the saved-take card (`"The full reading is ready"` with `Resonance (F1–F3)`, player, **Open in Recordings**, **Dismiss**; see [Practice resonance](PRACTICE-RESONANCE.md)). Failures show `"The full analysis failed"` / `"Your practice summary is saved."` with **Try again** when retryable.
- **Post-load warnings:** Grouped into one warning Notice (`"Two parts of this reading are missing"`). Progress bars move only when the numeric percentage advances.

## 3. State copy rules

- Titles state what happened in plain learner words; captions state impact, what is preserved, and the next action. Never apologize.
- Errors name the reported condition (`"The file seems cut short"`), never speculative guess lists or traits of the user's voice.
- Only offer **Try again** when retrying can succeed; otherwise link to the fix (`"Open Remote access"`).
- Denied microphone permission is a **warning**, not an error; red is reserved for failures (mic disconnect, unreachable server, refused key, stopped download).

## 4. Specific flows

### Analyzer download consent (browser build)

- Triggered only by actions requiring the analyzer: opening a saved reading, adding a file in Recordings, **Save and analyze** in Practice recap or take recovery, and **Download the analyzer** under Practice's exercise picker. Live Practice never triggers it on open or Start.
- **Returning to a saved reading:** Before showing a delayed consent sheet, Recordings checks the download size again. If the user installed the analyzer in Settings, the reading opens without a prompt.
- **Sheet:** `"Download the analyzer to this browser?"` with facts for **Size** (actual compressed transfer bytes from the release manifest, e.g., `"<N> MB; updates download only the parts that change"`), **Kept** (`"In this browser, for later visits and offline use, until this site's data is cleared"`), **Privacy** ([Voice and copy](DESIGN-VOICE.md#where-audio-goes)), and **For** (`"Analyzing the takes you save and the files you add"`). Actions: **Download and continue** / **Not now**. One prompt at a time across surfaces.
- **After consent:** Transitions to progress notice `"Downloading the analyzer"` (`"5.0 of <N> MB"`), automatically resuming the waiting analysis or save on completion. Failed downloads display `"The download stopped at <X> of <N> MB"` with **Try again** (resumes without re-asking) or **Not now**; insufficient quota shows `"This browser has no room for the analyzer. Free some space, then try again."`
- **After "Not now":** Saved readings show warning `"This reading opens with the analyzer"` with **Download and open**, Play, and Download; Practice keeps the recap with Save focused. If reading the download size fails, announces `"Couldn't get the analyzer's download size. Try again."`
- **Upgrades:** Devices that previously completed an analyzer install update silently on new releases (copying unchanged parts and removing the previous version); removing the analyzer in Settings revokes that consent.
- **Practice picker without analyzer:** Offers free practice and shows `"Exercises and today's session come from your recordings and need the analyzer."` with **Download the analyzer**. If exercise loading fails with the analyzer installed, shows `"Couldn't load exercises."` + **Try again**.

### Take recovery, microphone, offline, and server states

- **Take recovery:** Warning notice at top of Practice holding a player, waveform, duration, and download icon, with **Save and analyze** (triggers analyzer consent if needed) and **Discard** (immediate with 8 s Undo). After local download, reads `"Downloaded, not saved here"` with **Save and analyze** / **Remove from this browser** (undoable).
- **Microphone:**
  - *Prompting:* Progress notice `"Waiting for your browser"` explaining permission, level monitoring, recording window, and privacy.
  - *Denied / missing:* Warning + recovery instructions in place of the gauge, **Try again**, and `"Add a recording instead"`.
  - *Mid-take disconnect or hidden tab:* Error (disconnect) or warning (hidden tab) preserving captured audio, offering **Discard** / **Review the take**.
  - *No voice:* Warning `"No voice was heard in this take"` with **Back to exercises** and **Try again** circle.
- **Offline (browser):** Single `"You're offline"` notice listing available vs. online-only features; after `"Got it"`, a persistent `"Offline"` header/sidebar chip reopens it. Uploads without an installed analyzer queue as `"waits for a connection"`.
- **Server unreachable / refused key (installed):** Auto-retrying error notice with **Try now** (last view remains readable at reduced opacity; server-dependent actions disable with `"needs the server"`). Refused access key shows `"Your access key wasn't accepted"` with **Open Remote access**.

## 5. Shell rules touching states

- **Phone tab bar:** Four equal links (`Practice` · `Recordings` · `Progress` · `Settings`). Start lives inside Practice's transport, which replaces the tab bar from Start until the recap resolves.
- **Desktop sidebar (≥ 640 px):** Collapses to icons while a take is running (from **Start** until **Stop**) and expands again during recap ([App shell §6](DESIGN-SHELL.md)). Holds the `"Offline"` chip above the theme toggle when offline.
- **Top bar (phone):** Wordmark + theme toggle at rest; collapses to 48 px with page name on scroll; shows exercise label + feedback chip while running; shows Back chevron + parent name + sub-page title on sub-pages.

## 6. Explain sheet examples

- **Pitch (externally anchored):** Plain explanation, evidence strip (step 1 filled), uncertain-pitch condition when present, **Read more**, and Pitch search range setting link.
- **Resonance (continuity-tested):** Unit equivalence note (Hz vs. cm), background-noise condition when present, **Show in cm** toggle.
- **Voice quality, estimated (CAPE-V, externally validated perception / experimental):** Four ratings with ± typical-error spans on 0–100 neutral rails, `"not a gender score, and not a diagnosis"`, and short-recording condition when present.
