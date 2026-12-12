# Recordings reading (`#recordings/<id>`)

Specification for the single-recording reading view, phone reading, and All measurements sub-page. The list/rail is specified in [Recordings library](LIBRARY.md), shared component anatomy in [Recordings components](RECORDINGS-COMPONENTS.md), Compare in [Compare](COMPARE.md), and loading/error states in [Reading states](READING-STATES.md).

## Desktop reading

- **Header:** Recording display name (28/600, per [Presentation policy](../presentation-policy.md)) with month-first date and duration (`"Free practice Oct 28 5:40"`), plus Secondary **Compare**, **All measurements** and **Re-analyze** (`rotate-ccw`, disabled until audio loads; hidden while the Transcript header displays **Re-analyze with your words**). Readings have no Delete button (recordings delete from the library list).
- **Headline and hero band-scales:** Second-person past-tense headline naming every metric that has a band (Design system §7), provenance line (`"Bands from your reference profile. Edit bands"`, or `"No bands yet. Choose a profile"`, always evaluated against the user's current bands per [ADR 0010](../../adr/0010-saved-reports-use-current-bands.md)), and three hero band-scales (Pitch, Resonance as D4 in Hz or cm, Expressiveness) followed by recording-quality notes. The bundled sample recording (`#recordings/sample`) is fixed to the feminine reference profile (`"Bands from the feminine reference."`) with no Re-analyze or transcript editing.
- **Reading unit (≥ 640 px):** Transcript window + Timeline + Play bar size together to fit one viewport height (with 24 px below the Play bar) once the header and hero scales scroll past:
  - Default sizing: 7.5 transcript rows (56 px each; 32 px `"No words"` rows fit more), 36 px lane gaps, 150 px pitch / 110 px resonance lanes.
  - On shorter viewports, space compresses in order: lane gaps shrink to 20 px, lanes shrink to 100 px / 72 px, then visible transcript rows decrease (minimum 4 rows, keeping the cut bottom row last as scroll cue). Extra viewport height expands lanes up to 1.4×.
  - The Play bar pins to the bottom of the reading column whenever its anchor scrolls below the viewport.
- **Transcript phrasing:** One row per sentence or breath group (split on pauses > 0.6 s, or `.`/`?`/`!` followed by pause > 0.2 s; phrases > 10 s or > 25 words split at punctuation or longest pause keeping ≥ 3 words per side). Non-word Whisper artifacts over humming/chanting are dropped; voiced stretches ≥ 2 s without words appear as `"No words"` rows.
- **Timeline interaction:** Opens at the `"Timeline opens at"` preference (default **Phrase**). **Phrase** fits the active transcript row ± 0.5 s (min 4 s; 12 s centered for rows > 20 s or takes without transcripts); **Full** shows the full take; `−`/`+` scale the window by 1.5× between 4 s and full length. Clicking the canvas plays from that point; `←`/`→` seek 1 s (`Shift` 5 s).
- **Detail boundary:** No secondary metrics appear on the main reading; all remaining metrics live one tap away on **All measurements**.

## Phone reading (< 640 px)

- **Header:** Back button `"‹ Recordings"` (returning to the library at its scroll position); recording name, date, and duration render in the page body.
- **Play bar:** 44 px bar docked above the tab bar (Play, `"3:50 of 5:40"`, Loop phrase, `1×`, 2 px top seek rail). Page bottom padding clears the play bar, tab bar, and docked timeline.
- **Flow:** Headline, provenance, three hero band-scales (Standing geometry with 14 px edge numbers), inline transcript rows (first 6 row-equivalents + **Show all N rows**), and full-width stacked **Compare**, **All measurements** and **Re-analyze** buttons at the bottom.
- **Docked timeline:** When a recording has a transcript and the transcript enters the top half of the screen (or receives keyboard focus), the compact timeline (56 px / 48 px lanes, 4 s Phrase window, caption + **Phrase | Full**) docks above the play bar and follows playback. Horizontal drag moves the Cursor readout above the lanes; vertical drag scrolls the page. Takes without a transcript keep their standard timeline inline in the page and never dock.
- **Fold target:** On 390×844 installed viewports at 100% text, the headline, provenance, and three hero scales aim to sit near the first screen above the 44 px play bar (`tests/e2e/layout.spec.mjs` tracks exact fold measurements).

## All measurements

Opened in place of the reading via **All measurements** (desktop keeps the library rail and shows a quiet Back button above the `"All measurements"` heading; phone uses header Back; Back returns to the reading's scroll position with focus on **All measurements**).

- **Section order:** Pitch, Resonance, Weight & quality, Spectral & sibilants, Vowels, Not measured.
- **Family leads:** Each family leads with its canonical metric ([Presentation policy](../presentation-policy.md)). Pitch, Expressiveness, and Resonance (D4 in Hz or cm) use standing band-scales in metric hue; other families lead with a 24/600 value row.
- **Metric rows:** Single `surface.1` list with `line` dividers: metric name + Explain control, tabular 16/600 right-aligned value (never wrapping across lines), evidence tier caption below the name, and compound breakdown below the value (`"p5, median and p95; IQR 43 Hz"`). Jitter and shimmer share one row. Definitions live in explain sheets, never inline captions.
- **Vowels:** Vowel space (F1 vs. F2 scatter with non-overlapping vowel medians) and F2-per-vowel bar chart, both in resonance hue with `(Hz)` axes (side by side where two 300 px charts fit).
- **Your vowel baseline** precedes the vowel charts for saved passage readings. Show the count at that take, or explain that the goal, alignment or common vowels are missing. Count only readings of the same passage with compatible formant settings and methods, at least three distinct vowel and stress labels and five verified tokens. Explain sparse or incompatible readings. After the third eligible take, show the mean percentage and each matched vowel's code, sound, example word, stress and baseline and current F1–F3 in Hz. Show **Within baseline variation** up to the individual repeatability threshold. Use the largest absolute baseline deviation for each vowel and three times the largest absolute take mean for the headline, both floored at 0.015 in log units. This descriptive rule carries no formal confidence interval. Keep this detail unscored and separate from the whole-recording Resonance scale. For browser readings with unavailable alignment, explain that the installed app can match vowels to the passage. Show verified comparisons restored from backups in either version.
- **Not measured:** Lists each unavailable metric with its registry reason.
