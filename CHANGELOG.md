# Changelog

## Unreleased

- The user guide is rewritten at about a fifth of its length, in 18 pages instead of 27.
  **All measurements** shows 11 measurements, and Settings has half the text. Every other
  metric is still saved and appears in the CLI, HTML and Markdown reports.
- **Voice quality, estimated** gives the typical error of its severity rating, about 14 points.
  It gave the average over four ratings, about 11. Its help text also says that longer pauses
  raise it, and the text for CPPS and HNR says what else moves them: pauses and pitch.
- **Pin matching take** in Practice now needs a take with the same setup tag, which stands for the
  microphone, browser and site data, as well as the same vowel and step. Without one, or while the
  browser does not say which microphone is in use, **Pin another take** offers the newest take of
  that vowel and step, or else of another one, and **Your mark** says what differs or is not known.
  On Windows, record a new take to pin if your sound chip has more than one microphone: a take
  saved before this version from the default microphone can have the tag of another one. Its new tag
  can also make **Progress** break the line and **Compare** say “Recording setup changed” between a
  take from before this version and one from after it. If the default microphone shares its name with
  another one of the chip, new takes from it have no tag, and both pages say “Recording setup unknown”
  unless they find another difference.
- Practice says before a take that the app cannot hear strain and to stop if your voice hurts.
- If the check for unsaved recordings fails when the app opens, a notice says so and offers
  **Try again**.

## v0.4.0

### Before upgrading from v0.3.0

- Export a full backup before opening the new browser version. It upgrades
  the local database from version 6 to 7. The old client cannot open the
  upgraded database. To recover newer recordings, use a version that can
  open version 7 and export a backup before changing clients.
- For the installed app, stop the service and copy both the data and
  configuration folders. To roll back, restore both copies with the matching
  app version. Reinstalling old code alone cannot recover deleted rows.
  Keep any recordings made since the snapshot separately.
- Both editions still write version 4 `.vab` backups and read versions 1–4.
  A restored retry can replace a recording and inherit its edits and Practice
  link only when the stored audio matches. Otherwise it runs independently.

### Analysis and confidence

- The installed app and the browser share a Rust core for live feedback,
  saved measurements and Practice exercises. A source installation needs
  [the pinned Rust toolchain](README.md#run-it-from-source). The browser
  includes the WebAssembly analyzer and can save a take offline.
- Saved analyses now use peak-to-peak shimmer. The retrained
  `pvqd-perception-v4` model restores CAPE-V predictions with automatic
  formant-ceiling search. Existing saved predictions remain available.
- **Pitch range** spans the 5th to 95th percentiles of voiced frames.
  Compare flags older readings that used the minimum and maximum. Reanalyze
  the earlier recording to compare readings with the same method and settings.
- New pitch readings have moderate confidence with either clipping or low
  signal-to-noise ratio and low confidence with both. This grade describes
  recording conditions. Older reports keep their stored grade until reanalysis.
  Progress leaves low-confidence pitch points unconnected.
- CLI and report labels call the resonance value in centimeters **Apparent tract length**.

### Practice and comparison

- Choose **Set as reference** in Recordings to compare new takes with one
  recording per goal. Reading takes must use the same passage. You can
  choose a custom passage in Settings.
- Compare shows pitch and whole-recording resonance values side by side.
  [Repeated readings](benchmarks/NO_CHANGE.md#pitch-and-dispersion-decisions)
  varied too much to call a difference a change or a pair steady. When the
  recording setup changes or is unknown, Compare also withholds judgments
  about resonance scale. Progress leaves gaps and keeps the readings.
- **Vowel shift** compares the same vowel with your calibrated baseline.
  Pitch alone can move the percentage. Repeat at a similar pitch.
- Browser imports can run up to 30 minutes within the file size limit.
  Live takes still stop at five minutes. After an interruption, the browser
  keeps the take log until it verifies that a saved recording owns the audio.
  A retry can reuse completed analysis stages when the input and runtime match.

## v0.3.0 (2026-12-01)

Everything since the `v0.2.0` release. The headline is a
full front-end redesign into four hash-routed surfaces, a coached practice
loop, live microphone feedback, and an installable PWA, on top of a steady
stream of realtime-performance, correctness, and CI hardening work. The
front-end was then converted to Vite and strict TypeScript, and the same UI
now also builds as a static browser product that analyzes on the user's
device. Grouped by theme rather than one line per PR.

### Installed server and doctor

- `vocal-analyzer serve` answers only requests addressed to a loopback name,
  the `--host` address (except `0.0.0.0`) or a name allowed with
  `VOCAL_ALLOWED_HOSTS` or `--allow-host <name>`, and warns when `--host` is
  reachable from other devices and no access key is set.
- `vocal-analyzer doctor` says whether the transcription model size chosen in
  Settings is downloaded and what a missing ffmpeg disables.

### CLI and HTML report text

- The summary says "resonance" for formant dispersion, states each value once
  without "descriptive" hedges, says once that pitch and resonance can change
  separately, and reports a recording without usable formants in one sentence.
  It no longer mentions the whole-recording formant baseline, which is
  unchanged.
- The resonance row of the metric tables is headed "Resonance". The resonance
  metric's `label` in result payloads changes with it, including for saved
  results, whose metric displays are rebuilt when read. Keys and values are
  unchanged.
- Speaker similarity is explained with the glossary's sentence, and the profile
  descriptions are shorter.

### CLI and JSON report

- The JSON report from `vocal-analyzer analyze` adds `resonance_scale`: how
  far the recording's whole spectral envelope sits above or below that of a
  set of reference speakers (`scale`, 1.0 = their average), with its 95%
  interval. It needs at least 3 seconds of voiced running speech; a sustained
  vowel has no estimate. The app still shows formant dispersion.
- The JSON report adds `sibilants.wide_band`: sibilant moments measured
  between 1 and 11 kHz at the recording's own sample rate, for recordings at
  22.05 kHz or more. The app's sibilant numbers stay at 1–8 kHz.
- The JSON report's `provenance.analysis_settings` records the
  `--max-formant` ceiling and whether `--no-preprocess` was used.
- `analysis.formants` adds `ceiling_search_ran`, `reduced_order_search_ran` and
  `f4_refit_adopted`: whether the formant-ceiling search chose the ceiling,
  whether its surplus-pole retry ran and whether F4 came from its four-formant
  refit on this recording. Method versions no longer depend on any of them; with
  the ceiling search on, the formant, corrected H1–H2, H1–A3 and coherence
  fields carry new versions (ADR 0013).
- With the ceiling search on, a broad pole in the F4 slot of the five-formant
  fit is replaced by F4 from a four-formant fit at the same ceiling when that
  fit keeps F1–F3 and gives a narrower F4 above F3, which changes F4, formant
  dispersion and apparent tract length on those recordings. A result
  without whole-recording formants records `f4_refit_adopted` as false.
- `vocal-analyzer migrate --rebuild-index` refuses to run while a server uses
  the same data folder, and a server does not start during a rebuild. A
  rebuild run again after one stopped partway puts the original index back
  first and keeps the record of deleted recordings, so a later backup restore
  does not bring them back.

### Vite/TypeScript front-end and browser product

- Convert the front-end to strict TypeScript ES modules under `web/app/`,
  built by Vite into `src/vocal_analyzer/web/build/` (`make web-build`),
  which FastAPI, the wheel and Docker serve. This replaces the
  window-global script modules.
- Route every surface through one typed `ApplicationOperations` interface
  with contracts generated from the Python models; the build mode selects the
  HTTP adapter (local server) or the browser adapter.
- Add the browser product: the shared Python analysis pipeline runs in a Web
  Worker on Pyodide with a pinned, source-built WASM Parselmouth/Praat
  runtime; sessions, recordings and preferences persist in IndexedDB and OPFS;
  Practice runs the streaming analysis in the same worker.
- In the browser product, Settings exports a full `.vab` backup and imports
  one, reporting how many recordings were imported and skipped; an import
  never replaces data saved on the device. Settings also shows storage use,
  requests persistent storage (also requested when a recording is saved),
  lists downloaded packages with their size, removal and source links, and
  offers files left without a database entry for download or deletion. The
  header shows the analysis runtime download with its size. The
  runtime downloads when something needs it: an analysis, live capture,
  Practice, opening a saved report, or Install in Settings. Loading a page,
  Home and the Studio library do not download it, so after Remove package it
  stays removed until then.
- Replace the classic app-shell service worker with a package service worker
  that installs hash-verified runtime packages and the app shell for offline
  use, and assemble immutable Cloudflare Pages releases with source and
  license delivery (`docs/deploy/browser-pages-release.md`).
- Browser/native parity is not yet a passing gate: native arm64 macOS differs
  from x86_64 and the WASM build on a voicing boundary.
- The first browser release does not include speaker similarity: no speaker
  model ships with it, and a take analyzed with a speaker reference says so
  in Studio under "Not measured". Making the speaker model
  installable in the browser is still to do.

### Four-surface UI redesign

- Replace the single Analyzer/Benchmarks dashboard with a single-page app
  across four hash-routed surfaces — **Home**
  (`#home`), **Studio / Analyze** (`#analyze`), **Practice** (`#practice`),
  and **Settings** (`#settings`) — with SPA routing, a shared top rail, and
  a redesigned gender-spectrum app icon.
- Build the front-end on a Tailwind v4 design system compiled to a committed
  CSS bundle: tokens, light/dark theming, component styles, and web fonts
  (documented in `docs/design/design-system.md`).
- Drive Home from a block registry (`descriptors.ts`): hero verdict, progress
  trend chart, standing strip, recordings/sessions list, and a monthly
  consistency read, with a **Customize** layout mode to reorder, hide, add,
  or swap blocks per surface.
- Rebuild Studio as a master-detail recording **library** with an anchored
  gender-perception spectrum, family "patch-bay" metric tiles, and a
  pitch + formant-dispersion timeline (Phrase / Full zoom).
- Add preference and UI-catalog infrastructure (`preferences.json`,
  `ui_catalog.py`) so per-surface layout and display choices are validated
  against a served catalog. Several rounds of visual-parity and load-flash
  polish followed the initial port.

### Guided practice loop

- Turn Practice from a live-measurement panel into a **coached session
  loop**: a warmup → drill → phrase → carryover session ladder with a
  per-visit stage machine and a "switch to free practice" escape hatch.
- Add self-controlled feedback fading — **Guide / Glance / Blind** modes
  (persisted per surface) — with carryover stages forced to Blind so the
  ear leads.
- Score a live exercise contour from realtime packets, show a stabilized
  resonance gauge and a pitch center marker with per-metric dwell, and add
  an external-focus cue card.
- Add an **ear-first take recap**: listen-back player, a 1–5 self-rating
  blurred until you rate or reveal it, and a delta versus your recent
  average. Resonance stays reported as formant dispersion in Hz — never a
  0–100 score.
- Cluster practice takes into per-day, per-exercise **sessions** on Home
  with deltas and honest trend copy, plus a practiced-days consistency row.

### Live microphone preview

- Stream microphone audio over a same-origin WebSocket to a local streaming
  analyzer and show low-latency pitch, level, and experimental resonance
  previews while you speak; **Stop** finalizes the take through the normal
  batch pipeline and **Discard** drops it.
- Add the realtime contract, engine primitives, streaming sibilant
  accumulation, browser transport, and cap-triggered finalization, with
  review-driven hardening passes.
- Remove Studio's live microphone panel, which no control could open;
  Practice is the live-recording surface.

### A/B compare & phrase consistency

- Add A/B comparison in Studio (deep-linked via `#analyze/<a>/vs/<b>`) and a
  phrase-consistency read across takes.

### Realtime & render performance

- Coarse-to-fine Burg corridor ceiling search in the offline formant engine.
- Batch realtime packets per drain and denormalize session headlines.
- Coalesce render-hot paths (M8/M9/M10): patch just the in-flight Home
  row on progress frames instead of rebuilding the surface, rAF-coalesce
  batched practice packets, and throttle timeline resize rebuilds.
- Realtime correctness/perf wave: fix a disconnect-ack session-slot /
  worker / tempfile leak, move recorder disk writes off the live-feedback
  path via an ordered background writer, and decimate the live-resonance
  stream to 16 kHz once at ingest (correct formant physics; ~26x throughput).

### Installable PWA & personal server

- Vendor Chart.js to drop the CDN dependency; add a PWA manifest and install
  icons.
- Add a personal-server story: a launchd service and tailnet HTTPS exposure
  (`docs/deploy/remote-access.md`).
- Ship a minimal, robust app-shell **service worker**: navigations and
  static assets are network-first with a versioned offline cache; `/api/*`,
  the WS upgrade, and cross-origin requests always bypass; an offline cold
  launch renders an app card instead of a browser error page. (Replaced by
  the package service worker; see the browser product section.)

### Gender-coding display model & preferences

- Make gender coding a **display-only** choice resolved client-side
  (`gender-prefs.ts`): a per-surface `surface_display` override falls back to
  the global `show_classification` default, and the Settings global switch
  resets per-page overrides. Web session reads always carry classification;
  the CLI still honors its own config flag.
- Add the Settings surface: editable targets, the gender-coding toggle, and
  display preferences; make preference updates resilient to partial failures.

### Correctness & robustness fixes

- Fix the Class-A out-of-band formant bug: discard formant readings
  above the Burg ceiling.
- Crash-safe atomic writes for `config.toml` and `preferences.json`; local
  JSON persistence hardened against partial writes and corrupt blobs; a
  watchdog blob-scan, lost-update guard, result double-send fix, fsync, and
  event-loop offload in the web/storage layer.
- Keep saved-analysis statuses honest and harden the practice
  saved-analysis watcher lifecycle; surface engine failures instead of
  swallowing them; CLI compare and migrate paths report clean errors and
  recover backups on failure.

### CI, benchmarks & engine hygiene

- Cut test + CI wall time ~4–6x and CLI cold start ~2x; gate the whisper
  backend selector on server capabilities.
- Enforce a coverage floor, test on Python 3.11–3.13, make generated assets and
  the committed CSS bundle deterministic, and add a benchmark baseline gate
  with a recoverable scheduled PVQD run.
- Refactor the web layer (raise-style structured errors, split `api.py` into
  cohesive modules, typed response models) and decompose the
  `voice_quality.py` / metric-evidence monolith.
- Retrain the PVQD perception model on the current voice-quality and formant
  methods with the formant ceiling search on (`pvqd-perception-v2`):
  held-out macro MAE 11.181 against v1's 11.515 on the same split. The
  artifact declares the method versions it was trained on, and analyses
  measured with other versions are refused.

### Scope

- Remove the exploratory listening-test, PROM, and perceived-gender modeling
  work: those research instruments belong in a
  separate app so the core stays focused on understanding your own voice.

## v0.2.0 and earlier

See [docs/changelog-v0.1-v0.2.md](docs/changelog-v0.1-v0.2.md).
