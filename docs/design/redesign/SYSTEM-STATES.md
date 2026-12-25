# System states

Rules for notices, undo bars, confirmation sheets, microphone/offline/server states, empty states, and shell interactions across all surfaces.

## 1. Patterns

- **Notice anatomy:** Icon · title · caption · optional body (progress bar only when a numeric progress exists, short list, or recovered-take player) · at most two actions (recovering action first; end-aligned on desktop, left-aligned below text on phones).
  - Icons always indicate notice **kind**, never subject: progress = arc, warning = `triangle-alert`, error = `circle-x`, offline = `wifi-off`, finished = `check` (`text.2`, never green).
- **Undo bar:** Used for reversible removals (failed-job or empty-state delete, recovered take discard/remove, speaker reference delete, stray-file delete, older-analyzer removal, **Reset to the standard gauges**, Settings band reset). Acts immediately and holds the removed item's slot for 8 s (pausing on focus or hover; a second removal or leaving the screen commits the first).
- **Confirm sheet / dialog:** Used for actions that change app capability, overwrite settings, or permanently discard unsaved audio: restoring a backup (followed by 8 s undo bar), discarding an unsaved/undownloaded Practice take (`"Keep it"` / `"Discard the take"`), and deleting from the Recordings list ([Confirm delete](RECORDINGS-COMPONENTS.md#confirm-delete), immediate with no undo bar). Both buttons are Secondary, the non-destructive action comes first and takes focus, and nothing is red.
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
- If storage fills during analysis, the Recordings notice and failed row offer **Try again** after freeing space only when the audio was saved. A failed upload with no saved job offers **Dismiss**.
- Denied microphone permission is a **warning**, not an error; red is reserved for failures (mic disconnect, unreachable server, refused key, stopped download).

## 4. Specific flows

### Bundled analyzer (browser build)

The shell includes the analyzer. Once the shell is cached, Practice, Save, uploads, re-analysis, readings, transcript edits, Compare and Progress work offline without an analyzer prompt. Practice may prepare a short take during recap. Save follows progress and supports cancellation while preparation runs. If preparation failed, Save starts a new analysis from the stored take. Discard leaves no saved report.

Uploads accept up to 30 minutes. The stored audio must also fit the backup format's 128 MiB per-file limit. When either limit is exceeded, offer the longest whole-second prefix that fits both limits. For PCM, account for the sample rate, bytes per frame and container overhead.

When FLAC declares its sample count, check the size of the converted mono float WAV before decoding. For audio-only M4A and WebM, offer the shorter recording before decoding when the browser reports a duration more than half a second beyond the applicable limit. For unknown durations, video tracks and files near the limit, use the decoded sample count. Check the actual size before storage. Accepting the prefix requires no second decode. Store audio only after acceptance.

Practice capture still ends at five minutes. An interrupted analysis can resume from a compatible checkpoint on retry. Settings offers a separate download for optional speaker similarity.

### Take recovery, microphone, offline, and server states

- **Take recovery:** Warning notice at top of Practice holding a player, waveform, duration, and download icon, with **Save and analyze** and **Discard** (immediate with 8 s Undo). Discard deletes a held take only while it is unsaved. If another tab saved a take from the log, Save and Discard say `"This unsaved recording was already saved or discarded."` If another tab saved a held take, Discard brings the notice back with `"This recording was already saved."` After local download, reads `"Downloaded, not saved here"` with **Save and analyze** / **Remove from this browser** (undoable). When the startup check for unsaved takes fails, which includes a browser that blocks site storage: Warning `"Couldn't check for unsaved recordings"` with `"Nothing was deleted."` and **Try again**; it stays until a check succeeds, then gives way to the takes or to `"No unsaved recordings were found"` with **Got it**. A retry that fails adds `"The check failed again. Reload the page to check once more."` and the error.
- **Microphone:**
  - *Prompting:* Progress notice `"Waiting for your browser"` explaining permission, level monitoring, recording window, and privacy.
  - *Denied / missing:* Warning + recovery instructions in place of the gauge, **Try again**, and `"Add a recording instead"`.
  - *Mid-take disconnect or hidden tab:* Error (disconnect) or warning (hidden tab) preserving captured audio, offering **Discard** / **Review the take**.
  - *No pitch samples or [sustained audible sibilants](PRACTICE.md#speech-details-after-the-rating):* Warning `"No voice was heard in this take"` with **Back to exercises** and **Try again** circle.
- **Offline (browser):** Single `"You're offline"` notice listing available vs. online-only features; after `"Got it"`, a persistent `"Offline"` header/sidebar chip reopens it. Updates, external links and new model downloads need a connection.
- **Server unreachable / refused key (installed):** Auto-retrying error notice with **Try now** (last view remains readable at reduced opacity; server-dependent actions disable with `"needs the server"`). Refused access key shows `"Your access key wasn't accepted"` with **Open Remote access**.

## 5. Shell rules touching states

- **Phone tab bar:** Four equal links (`Practice` · `Recordings` · `Progress` · `Settings`). Start lives inside Practice's transport, which replaces the tab bar from Start until the recap resolves.
- **Desktop sidebar (≥ 640 px):** Collapses to icons while a take is running (from **Start** until **Stop**) and expands again during recap ([App shell §6](DESIGN-SHELL.md)). Holds the `"Offline"` chip above the theme toggle when offline.
- **Top bar (phone):** Wordmark + theme toggle at rest; collapses to 48 px with page name on scroll; shows exercise label + feedback chip while running; shows Back chevron + parent name + sub-page title on sub-pages.

## 6. Explain sheet examples

- **Pitch:** Plain explanation, uncertain-pitch condition when present, **Read more**, and Pitch search range setting link.
- **Resonance:** Unit equivalence note (Hz vs. cm), background-noise condition when present, **Show in cm** toggle.
- **Voice quality, estimated (CAPE-V):** Four ratings with ± typical-error spans on 0–100 neutral rails, `"not a gender score, and not a diagnosis"`, and short-recording condition when present.
