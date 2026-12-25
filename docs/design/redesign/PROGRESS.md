# Vocal Analyzer — Progress

Specification for the Progress trend page (`#progress`).

## Page states

- **Route and heading:** `#progress` (sidebar item and phone tab read `"Progress"`). Page `h1` is `"Progress"`, followed by the trend section whose title follows the active metric (`"Pitch over time"` or `"Resonance over time"` for the two frequency measures).
- **Loading:** Static chart Skeleton announced as `"Loading your progress"` for screen readers only.
- **Empty (no analyzed recordings and no practice):** Empty state `"Your trend starts with your first recording"` — `"Every analyzed recording and practice day is plotted here, so you can see how your voice moves over weeks."` with action **Open Practice**.
- **Load failure:** Error notice `"Your progress didn't load"` / `"Your recordings are still saved."` with **Try again**, displayed above whatever series can still render (such as the practice line alone). When only the practice list fails, it reads `"Your practice days didn't load"` / `"Practice days may be missing or out of date here."`.
- **Live updates:** Changing the resonance unit or band repaints the chart; a recording that finishes analyzing while Progress is open is added immediately.

## Trend chart

- **Controls:** Section header with two segmented controls on one row below the title:
  - **Metric:** `Pitch` | `Resonance` | `Expressiveness` (adds `Resonance scale` for a saved ratio and `Similarity` when two or more speaker-similarity points exist, naming its reference below the chart with no band; on phones, segment side padding narrows to 6 px and labels wrap as needed).
  - **Range:** `30 days` | `90 days` | `All` (real time axis; 30 and 90 days span the full window through today, `All` spans first to latest point). Opens on `Pitch` and `All`.
- **Band and y-axis:** Draws the active band as one `band.lane` strip with 1 px `--text-3` edges and right-aligned edge labels. Domain follows the band-scale rule (Design system §4: band ± one band width); values beyond the domain clamp to the edge (`data-overflow`). Values are whole-recording headlines (formant dispersion in Hz for resonance, formatted in cm when the resonance unit is cm). Under `Tracking only`, lines draw without a lane and the axis spans the plotted values ± 10% of their spread, labeling lowest and highest values on the right.
- **Series and legend:**
  - Recordings draw as a solid line with dots (latest dot larger); practice days draw as a 5/5 dashed line with hollow dots on the `Pitch` view only (`Resonance` and `Expressiveness` note `"Practice takes show on the pitch view only."` when practice data exists).
  - Legend appears beneath the chart only when both lines are drawn: `"Recordings"`, `"Practice"`, and `"Your band"` (when a band exists).
- **Compare shortcut:** Beside the legend, a Quiet link `"Hear Sep 1 against Oct 14"` opens Compare (`#recordings/<a>/vs/<b>`) for the farthest-apart eligible pair at least 14 days apart with no known setup mismatch (two reading takes also require matching saved passages). Dates are **month first** (`"Sep 1"`, adding the year when outside the current year, per Design system §7).
- **Single point:** One recording renders a single dot on the lane with `"Your trend starts with your next recording."`
- **Recording conditions.** Before filtering by date, compare each reading of the
  selected metric with every earlier reading since the last setup change using
  [Compare’s capture checks](COMPARE.md#recording-conditions). At the first mismatch,
  keep all dots and start a new line segment at the current reading. Mark that
  reading with a dashed vertical line. Use a neutral title such as “Pitch over time”.
  Name the most recent date of each kind of change and explain the reasons below the
  chart, as “Recording setup changed” or “Recording conditions changed” by Compare’s rule.
  If either of two adjacent recordings lacks a microphone identifier and the
  checks find no mismatch, leave a gap between the dots. Show “Recording setup
  unknown” once below the chart and use the same neutral title. Keep the date
  markers for known changes, even across an upload with an unknown setup.
  The playback shortcut can still open a pair with an unknown setup.
  Practice days lack capture metadata and remain a separate series.
- **Low pitch confidence.** Keep the dot for each low-confidence pitch reading
  and leave it unconnected on both sides. Use “Pitch over time” and explain
  the isolated dots below the chart. Keep the dates, setup notices and playback
  shortcut.
- **Measurement variation.** Pitch and whole-recording resonance show the readings
  without a change threshold, including when the resonance unit is cm. See the
  [repeatability study](../../../benchmarks/NO_CHANGE.md#pitch-and-dispersion-decisions).
  Resonance scale shows an approximate percentage based on the shorter usable
  voiced time of the latest two visible recordings, or the only recording’s
  voiced time. Unknown durations use the shortest measured floor.
- **Method-version boundaries:** When a metric's measurement method version changes between adjacent recordings, the line breaks at the boundary and labels it (`"Pitch measurement corrected: …"`).
- **Layout:** On desktop (≥ 640 px), Progress fills the content width between the sidebar and its outer margin (48 px at ≥ 1280 px, 64 px at ≥ 1600 px) and one viewport height, with the chart taking the remaining vertical space (minimum 320 px). On phones, the chart is 208 px tall in one column.
  Place Blind summaries and saved speech details below the chart section.
  They take no space from the desktop chart.

## Blind ear ratings

The Pitch view includes the [Blind ear ratings](PRACTICE.md#blind-ear-ratings)
summary under the chart. Both takes in each comparison must fall in the selected
range. Omit the note on other metrics or without three eligible comparisons.

## Blind retention and carryover

On Pitch, count a fully Blind take only if the latest preceding Guide or Glance
take for the same goal was on an earlier local calendar day. A Guide or Glance
take excludes subsequent Blind takes for that goal that day. Use the capture
start when available.
Count spontaneous speech separately by the Carryover stage or exercise, including
standalone attempts. A take can count in both. Omit empty groups. Ratings are
optional. Limit all three Blind summaries to the selected range since the latest
confirmed recording setup change or pitch method change. An unknown setup
leaves a gap in the recording line and keeps earlier Practice takes in the
summaries. Practice alone cannot establish a setup change.

For each group, match the latest take with a pitch outcome by the same context,
band and pitch outcome rules as ear ratings. Unscored takes count toward the
total only. Show daily median time on the exercise target or in the band
for the latest three comparable days, oldest first. With fewer days, give the
count and explain that there is too little information for a trend. These are
observations and do not establish lasting learning.

## Saved speech details

Under Pitch, show dated whole-recording details for pitch interquartile range
and sibilant centroid. Use the most recent reading in range for each. Show each
available measurement in Hz and include detected duration for sibilants.
Use the same setup and method cutoff as the Blind summaries. Keep the details
neutral and separate from the headline, band and live Practice series.

## Open

- Future additions (monthly counts, standings over time, practice summary) wait on a dedicated Progress design pass; nothing here assumes them.
