# Vocal Analyzer — Figma

Folder: the maintainer's Figma folder (not public). Everything design-related in Figma lives here.

| File | What it's for | Link |
|---|---|---|
| Vocal Analyzer — Design System | The library: Color (Dark/Light) and Layout variables, text and effect styles, icons, components. Publish it after every change. | (not public) |
| Vocal Analyzer — App | Screens built from library instances, one page per surface (Home, Studio, Practice, Settings & first run, System states), plus Explorations and Archive. | (not public) |
| Vocal Analyzer — Flows & feedback | FigJam: user flows, the feedback inbox and open questions. For thinking and sticky notes, not final designs. | (not public) |

Source of truth: the spec in `docs/design/redesign/` and the token file [`src/vocal_analyzer/web/static/tokens.css`](../../../src/vocal_analyzer/web/static/tokens.css) win over Figma. When the two disagree, fix Figma, or update the doc first and then Figma.

## How the folder is organized, and why

- **One library file, separate from the screens.** The library changes slowly and on purpose, and screens change all the time. Keeping them apart means a stray edit to a screen can never change a component. Publishing the library is the release step, and screens pick up changes through "Updates available".
- **One product file, one page per surface.** Each page has a Section per state ("Home — history", "Home — first visit"), with phone frames (390 wide) first, then desktop (1280). A Section's name is its status: start it with "In progress", "Ready for review" or "Ready to build".
- **One FigJam board for messy work.** Flows, critique and loose feedback go here, so the App file stays clean enough to hand to the build.
- **Explorations and Archive pages** inside the App file. Try new ideas on Explorations, then move what's chosen onto the surface page. Move superseded screens to Archive instead of deleting them.
- **Add new files only when a new kind of work starts**, for example "Vocal Analyzer — Marketing site" or "Vocal Analyzer — Research". Name every file "Vocal Analyzer — <purpose>".

## The 29 Oct 2026 overhaul frames

The Phase 1 frames for the UI overhaul (sidebar and four-tab shell, Recordings with Select mode, the reading, Practice, the "?" sheet, Compare, the Progress and Settings wireframes) sit on the App file's Explorations page in a column of sections named "29 Oct — …", with a "29 Oct — read me" frame ([134:43234](App file, node 134:43234)) listing them. The 28 Oct sections beside them are the earlier pass and stay for comparison. The surface pages below still show the Session 0–5 screens; a surface's page is redrawn when its code ships.

## What's in the App file (18 Oct 2026)

All Sections are "Ready for review". Each holds the screen in Dark and its Light copy.

- **Home:** phone history, phone first visit, desktop history.
- **Studio:** phone library, phone reading, desktop reading (rail, transport card, hero band-scales, timeline, transcript rows, Everything measured; the All measurements page of #1219 is not drawn yet).
- **Practice:** phone idle, running Guide, Glance, Blind, recap listen and rate, recap numbers; desktop running (pitch and resonance).
- **Settings & first run:** first run steps 1, 2 and 4; Settings phone and desktop.
- **System states:** analyzer download consent, analysis lifecycle, take recovery, microphone blocked, offline, deleted with undo, explain sheet.
- **Start here** lists the open questions and the library gaps found while building. Each surface page ends with a "Local components — promote to library" Section: patterns the library doesn't have yet (Band editor, Player strip, Phrase card, Waveform, Action bar, Sheet handle, Menu item and others).

## Conventions in the files

- Colors, spacing and radii are variables. The `Color` collection has Dark and Light modes. Each variable's Web code syntax is its CSS name in `src/vocal_analyzer/web/static/tokens.css` (for example `var(--status-in-fill)`), including the `va-` names that file uses where Figma's name collides (README.md, "Token names that differ from Figma"): `line` is `var(--va-line)`, `radius/sm` is `var(--va-radius-sm)` and `radius/xs` is `var(--va-radius-xs)`.
- A frame switches theme by changing its variable mode (select the frame, then Layer panel → Apply variable mode). Screens are drawn once in Dark and copied into Light, never redrawn.
- Components are named as in the component → class table in `README.md`, and each description names its CSS class. Variant properties use `Property=Value` (for example `Style=Primary, Size=Dense, State=Default`).
- Text is set with text styles (Atkinson Hyperlegible Next) and never by hand.
- Band-scales: to place a value on an instance, set padding on its rows (Design panel → Auto layout). Band row: left = where the band starts, right = the space after it ends. Dot row: left = the value minus half the dot. Connector row: from the dot to the nearest band edge. Figma can't resize layers inside an instance, which is why it's padding. In the App file each band-scale's layer name records its values ("Band-scale · band 0.333–0.667 · dot 0.548").
- Don't detach instances. If a component can't do something, change the component in the library, or note it on the library's Parking lot page.
- Every color, padding, gap and corner radius inside the components is a variable, as are control heights. Plain numbers remain only for drawing geometry (icon sizes, the switch knob, chart demo data), band-scale positions and fixed component widths.
- Dev Mode (Shift + D) is the handoff view: variables show their CSS names, component descriptions name the `va-` class, and annotations (Accessibility, Development) carry aria roles, hit areas and behavior rules.
- Manual step still open: switch on Tabular figures in the Number/* and Display/* text styles (Type settings → Details → Numbers). The plugin API can't set OpenType features.
- Draft copy is flagged in the library's Parking lot (rating question, evidence-tier sentences, Explain sheet sample).

## Library contents (v1.2, published 18 Oct 2026)

Foundations: Color (Dark/Light), Layout (space with half steps, radius, size, gutter, band-scale geometry, chart, motion), 26 text styles, 4 effect styles, 38 icons + brand mark.
Components: Band-scale (Inline, Standing, Hero — In, Near, Out, No band, Low confidence), Status pill, Live readout, Live gauge (In, Near, Out), Chart/Trend, Chart/Legend, Timeline/Desktop, Button, Action circle (Practice, Start, Try again, Play, Stop), Switch, Segmented control, Field, Select, Explain control, Rating, Radio option (Desktop, Phone), Stepper, Chip, Delta, Standing, List row, Next card, Section header, Notice, Undo bar, Explain sheet, Evidence tier, Confirm sheet, Empty state, Skeleton, Blind card, Header/Desktop, Header/Phone (Rest, Scrolled, Running), Tab bar, Transport.

Changed since v1.1: half-step spacing and small radii as variables; band-scale positions set by padding; Radio option Layout=Phone; tokenized component internals.

Changed for v1.3 (26 Oct 2026, in the library file and waiting to be published): Evidence tier has the five tiers of DESIGN.md §5 and no "n of 4" counter; component descriptions name the shipped classes (`.va-band-scale`, `.va-status-pill`, `.va-gauge` with its `.lg-*` parts, `.va-explain-sheet`, `.va-nav__link`) and the D10 scale; descriptions that showed `&quot;` as text are fixed; the Cover's version chip reads v1.3. The variables already matched `tokens.css`. Opacity variables are percentages in Figma (`chart/older-take-opacity` = 45) where CSS uses fractions (`--chart-older-take-alpha: .45`).
