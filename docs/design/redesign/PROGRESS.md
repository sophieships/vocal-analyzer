# Vocal Analyzer — Progress

Progress is the trend page of the 29 Oct 2026 UI overhaul. It took Home's trend when Home was removed (the maintainer, 29 Oct 2026); everything else Home drew is gone: the headline and standings (the reading in Recordings has them), the Next card, the eight-row list (the Recordings library is the list) and the first-visit block (first run and Practice cover it). The desktop frames are the 4 Nov desktop-width section (166:45584) of the App file's Explorations page at 1280 and 1920; the earlier wireframes are the "29 Oct — Progress (wireframe)" section of the App file's Explorations page at 390, 1280 and 1920 (Figma); Progress gets its own design pass after the Phase 1 surfaces, and until then this file is the spec.

## Page

- Route `#progress`; the sidebar item and the phone tab read "Progress". The page's `h1` is "Progress", followed by the trend section, whose own title names the metric ("How your pitch has moved").
- Loading: a chart Skeleton, "Loading your progress" for screen readers only.
- Nothing analyzed and no practice: the Empty state "Your trend starts with your first recording", "Every analyzed recording and practice day is plotted here, so you can see how your voice moves over weeks.", with Open Practice.
- The session list failed to load: an error notice at the top, "Your progress didn't load / Your recordings are still saved." with Try again, over whatever the trend can still draw (the practice line on its own).
- A changed resonance unit or band repaints the chart; a recording that finishes analyzing while the page is open is added.

## The trend

The Chart/Trend behavior carried over from Home.

- Title "How your pitch has moved" (follows the metric). A Section header with two segmented controls on a row under the title: Metric Pitch | Resonance | Expressiveness, and Range 30 days | 90 days | All (real time axis; 30 and 90 days draw the whole window up to today, All runs from the first to the latest point). The trend opens on Pitch and All.
- Band as one `band.lane` with 1 px `--text-3` edges at its low and high value and its edge numbers at the right; the y range follows the band-scale's scale rule (Design system §4), band ± one band width, and a recording beyond it clamps to the edge (its dot carries `data-overflow`). Values are the whole-recording headlines; resonance is formant dispersion in Hz, with the axis numbers in cm when the resonance unit is cm.
- Recordings solid with dots (the latest larger), practice days dashed 5/5 with hollow dots; practice plotted on pitch only, and the resonance and expressiveness views say "Practice takes show on the pitch view only." when there is practice. Legend under the chart, only when both lines are drawn: line samples "Recordings", "Practice" and a lane swatch "Your band" (when there is a band).
- Beside the legend a Quiet "Hear Sep 1 against Oct 14" opens Compare (`#recordings/<a>/vs/<b>`) for the eligible pair farthest apart in range. The link is hidden when there is no eligible pair at least 14 days apart. Two reading takes are eligible when their saved passages match. Dates are day first, with the year when it is not this year.
- One recording: a single dot on the lane and "Your trend starts with your next recording." Tracking only: lines, no lane, and the right edge names the lowest and highest value drawn; the axis spans them plus a tenth of their spread.
- When a metric's measurement method changes, the line breaks there and the trend says "Pitch measurement corrected: …".
- With two or more speaker-similarity points the Metric control gains a fourth option, Similarity (no band, with its reference named under the chart), so the one place that plots similarity stays. On a phone the segments' side padding narrows to 6 px so the four keep one row at 100 % text.
- On desktop (from 640 px) the page spans the width between the sidebar and its margin (48 px from 1280 px, 64 px from 1600 px) and is one window tall: the chart takes the height the window leaves under the title, the controls and the legend, at least 320 px (the maintainer, 4 Nov 2026; Figma section 166:45584). On phones the chart is 208 px tall, one column at the gutters.

## Open

- Progress's own design pass (what else the page shows: the month's counts, the standings over time, a practice summary) comes after the Phase 1 surfaces. Nothing here presumes it.
