# Studio (Session 2) — design decisions

Canvas: "Studio redesign" (Design artifact), built on the Session 0 design system (tokens.css and the Design System component stylesheet, copied into the canvas under ds/vocal-analyzer; classes in `README.md`). Revised once against the Session 2 critique checklist (see "Revision 2" at the end).

## Library
- Routes: `#studio` is the library, full width at every width. `#studio/<id>` is one reading. Opening Studio never opens the latest recording by itself; a "Latest: …" link at the top of the library opens it.
- Header: the page title "Library" and a Primary Dense "Add recording" (several files at once; on desktop a drop anywhere on Studio does the same).
- Grouped by week, newest first, day in each row. Weeks are ISO weeks starting Monday (Sophie, 2026-10-24 on #899). Headings name the week and its dates: "This week 12–18 Oct", "Last week 5–11 Oct" ("27 Oct–2 Nov" across a month). Older recordings group by month: "Earlier September", with the year outside the current year ("Earlier December 2025"). Files still uploading or analyzing lead This week.
- Search over names (labels and filenames), placeholder "Search names"; one filter: All / Recordings / Practice. Practice holds the takes Practice saved. Transcript words join the search once there is a transcript index, which is out of scope for this wave (#1082).
- Rows: name (long names wrap), date sentence ("15 Oct, 0:24"; a take Practice saved adds ", practice take"), median pitch in status ink over an inline pitch band-scale, always-visible ⋯ (the action sheet with Delete recording).
- Selection = open one reading. Multi-pick exists only for Compare: Compare (Quiet, shown with two or more recordings) turns the rows into numbered pick circles, and a bar above the list reads "Pick two recordings to compare.", then names the two takes by date, older first ("Compare 9 Oct and 15 Oct"), with Compare these and Cancel.
- Delete per row with an 8 s UndoBar in place; no bulk delete, no native confirm. In the server build a delete needs the server: while the browser is offline the ⋯ item reads "Delete recording — needs the server" and is disabled. The browser build deletes on this device and is always reachable.
- Failed analysis lives in its row (SYSTEM-STATES.md §2): "Couldn't finish" error chip, a one-line reason, Try again; Delete stays in ⋯. A Notice above the list appears only for news no visible row carries: a batch summary, or a failure whose row has scrolled out of view ("Couldn't finish take.wav", Show it). Rows of this page's uploads: Uploading (caption) until the server has the file, Queued (chip, and "Waits for 1 other" while another of the page's jobs runs ahead) until the analyzer reports progress, then Analyzing with the analyzer's words ("Measuring resonance") and a progress bar with its percentage in the band-scale slot, plus a quiet Cancel where the page can stop the analysis (the browser build; the installed server cannot cancel a job yet). Cancelled = the caption "Not analyzed" with a quiet Analyze.
- States: loading = three Skeleton rows ("Loading your recordings"). Empty = the Empty state "No recordings yet" with one action, "Upload a recording"; Add recording, search and filters stay hidden until the first row. No search results = "No recordings match “…”." with Clear; an empty filter says "No practice takes yet." or "No recordings outside Practice yet.". A first load that fails = error Notice "The library didn't load", "Your recordings are still saved.", Try again; a later refresh that fails keeps the list on screen.
- Below 1024 px the library and the reading are two pages. From 1024 px the library stays beside the reading as a rail, 330 px wide, sticky and with its own scroll, then a 24 px gap and the 766 px reading; the open recording's row is marked current (`aria-current="page"`). Back and "Close this recording" return to the library at its scroll position, with focus on the opened row; a library still short when it shows (rows laying out under load) is scrolled again as it grows, until the position is reached, the reader scrolls, or 3 s pass. There is no push animation yet.

## Reading (default visible)
1. Desktop top row: the library rail (full height and sticky, with its own scroll) beside the transport card, the title row ("Harbour reading · 15 Oct, 0:24", the date as the library row writes it), headline and three hero band-scales. On a phone the reading has no rail; Back returns to the library.
2. Headline in second person, past tense, about the personal band only (never reference words). It names every metric that has a band and drops none, including one outside its band; when statuses differ it says so ("Pitch and weight inside your band; resonance 46 Hz under.", DESIGN.md §7). Provenance line "Bands from your feminine reference profile. Edit bands", naming the profile only while Studio's gender coding is on; with it off the line reads "Bands from your reference profile. Edit bands". With no band at all it reads "No bands yet. Choose a profile". The headline and the hero status words come from Home's code (`headline` in `home-logic.ts`, `channelRead` in `home-channels.ts`), so a near value reads "near your band, 15 Hz over" (the shared status phrase, DESIGN.md §4). A saved reading uses the current profile and bands, like every other surface, and names the current profile the same way; "Edit bands" changes what the reading shows (ADR 0010).
3. Three hero band-scales, one per row (label and Explain control / value / 16 px status left, scale right; stacked below 640 px). Each spans its band plus one band width each side, with the edge numbers on it; a metric without a band draws the rail and the dot. Resonance is formant dispersion in Hz, or vocal-tract length in cm when the resonance-unit preference says so. Reference underlay + one honesty line only when gender coding is on; the per-page switch is "Reference ranges" (Studio's override in `gender-prefs.ts`), and its caption, "Reference ranges, shaded light to dark: masculine, androgynous, feminine. An overlay you turned on, not a verdict.", shows only while it is on. Expressiveness has no underlay (its ranges are not gendered). The recording-quality notes follow the switch.
4. Timeline spans the full 1120 px frame below both columns — the largest object on the page: waveform, pitch lane and resonance lane (both bands shaded; each lane's range follows the band-scale's scale rule in DESIGN.md §4, so values outside the band are drawn), phrase lane (phrase consistency as % inside the pitch band), words lane. Full zoom shows phrase text; Phrase zoom shows words. Keyboard seek (←/→ 1 s, Shift 5 s) is documented in the timeline's explain control, not a caption.
5. Phrase cards directly under the lanes (tap to zoom), then the synced transcript (tap a word to seek).
6. "Everything measured" entry: a card with one sentence counting the take ("18 measurements in four families, two vowel charts, and 3 things this recording couldn't give."; a family or vowel-chart count is a word, the others are numerals; empty parts are left out), Show everything, and a Secondary Dense button per family with its count ("Pitch 3"). A measurement is a cell, so jitter and shimmer sharing a cell count once. Every family starts closed; its button opens it below the card and moves to it, pressed again it closes it, and Show everything opens or closes all of them. Opened families stay open while the same recording re-renders and close when another opens.

## Phone reading
- Header: the Header/Phone Back state, "‹ Library" with the recording's name, then Add recording and More (⋯). More opens the action sheet with Delete recording. The title row then shows only the date.
- Fold target: in the installed app on 390×844 (iPhone 13 Pro), at 100 % and at 125 % text (Safari page zoom at 125 %), the headline, provenance and all three band-scales fit above the docked player. In Safari outside the installed app the page may scroll. Budgets, estimated until #1085 measures them: headline 20 px, the 48 px hero track, the recording name in the header (so the page title is one line), reference words folded into the honesty line ("shaded light to dark: masculine, androgynous, feminine").
- No timeline on phones in this wave (Sophie, 2026-10-24 on #899): the phrase cards and the transcript carry the reading. The phone timeline below is kept for a later wave.
- Timeline (later wave): Phrase zoom by default with the playhead fixed in the centre; lanes scroll under it, so a horizontal swipe scrubs and a vertical swipe scrolls the page. Pinch changes the window (≈4 s to the whole take). Edge fades signal more content; the overview strip shows and drags the window. Words readable at ~95 px per second.

## One tap away: Everything measured
- Families: Pitch, Resonance, Weight & quality, Spectral & sibilants, then Vowels (F1×F2 scatter + per-vowel F2 bars, resonance hue only), Not measured (name + reason), How this was measured (analysis settings live here, not as cells).
- One cell design: label, explain control (with tier mark), value + unit at 24 px (single and combined alike), standing band-scale where a band exists, and a caption only when it says something about this take (band status). Definitions, "higher is…" guides, chart reading guides and the CAPE-V error explanation live in explain sheets.
- Combined cells span two columns (spread of pitch with band edge numbers, formants, vowel coverage, spectral tilt, sibilant shape, predicted CAPE-V ratings with ± typical error drawn as a span).

## Compare
- Person picks both takes. Shared transport: "Hear 9 Oct / Hear 15 Oct" keeps relative position.
- Overlay on recording progress 0–100 %; newer at full strength, older in the same hue at opacity 0.45 (`--chart-older-take-alpha`).
- "What moved" table: Delta pattern + two-dot inline band-scale; a two-dot legend in the section header replaces the footnote; "read against your bands" lives in its explain control. Method changed → chip, one-line reason, "Re-analyze 9 Oct the same way" instead of a delta.

## States
- Loading = static skeleton of the real layout; title and player appear immediately.
- Analyzing = progress Notice with phase steps and Cancel; audio playable meanwhile.
- Failed (the open reading) = error Notice naming the condition and what is kept; Try again first (omitted when retrying can't help). The reading is not a row, so its failure is a notice at the top of the content column (SYSTEM-STATES.md §2).
- Warnings sit in the slot of the missing part (timeline, transcript), not in a top status line.
- No audio = player says so; play and Re-analyze disabled; reading complete.
- Gender coding off = underlays, reference words and the honesty line go; personal bands stay everywhere, including the timeline lanes.
- Low confidence (new) = hollow dot + shaded plausible span on the band-scale, hedged status ("near your band, about 15 Hz under", from the shared status-phrase function in DESIGN.md §4), "Lower confidence" chip, reason in the explain sheet under "In this recording". The reading marks a metric whose `extras.confidence` is `low`; its reasons are the recording-quality warnings whose reason code is in `extras.confidence_reasons`. The plausible span waits for the analyzer to report an interval per metric; until then the dot has no span.

## Demo data
- Bands come from the one sample profile in DESIGN.md §7 (feminine: pitch 165–255 Hz, resonance 1175–1300 Hz, expressiveness 3.0–6.0 ST), the same as Home.

## Additions to the design system
- Proposed, not adopted: an ExplainControl variant with a five-step evidence-tier mark inside the pill. The tier strip lives in the explain sheet (DESIGN.md §5).
- Adopted: the low-confidence band-scale treatment (hollow dot + spread) and its chip, in the Figma library's Band-scale sets; the hedged status phrase is in DESIGN.md §4.
- Adopted: Lucide `chevron-left` for the phone back affordance (DESIGN.md §5, `web/app/components/icons.ts`).
- Adopted: `--scrim` for the drop overlay and sheets, in `tokens.css` (dark rgba(8,8,12,.55), light rgba(27,26,33,.35)).
- Adopted for #1082: a 48 px hero track for the stacked hero rows on phones.

## Revision 2 (critique checklist)
- Two-second read: status words up to 16 px / 600; tighter hero rows; phone hero made to fit the first screen.
- Timeline biggest: moved out of the 740 px column to the full 1120 px frame with taller lanes (pitch 210, resonance 168); duplicate legend removed (lane labels carry the names).
- One cell design: unified value size, removed definitional captions.
- Footnotes removed: timeline keyboard hint, phrase and transcript captions, cell definitions, vowel chart captions, CAPE-V caption, "outlined: your band" (now edge numbers), compare dot footnote and "read against your bands" caption, "switching keeps your place".
- Phone timeline: centred playhead with lanes scrolling under it, a ~4 s window so words are readable, edge fades.
