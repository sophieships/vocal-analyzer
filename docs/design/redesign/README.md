# Redesign spec

This folder holds the spec for the redesigned web UI. It was imported on 2026-10-24 from the Claude Design project, which is now frozen; from that date this folder is the master copy. Copies elsewhere — the claude.ai project's `design/` folder and the Claude Design "Vocal Analyzer" design system — mirror it or are frozen snapshots; when they disagree, this folder wins. Figma pictures the spec ([FIGMA.md](FIGMA.md) maps the library to it): when Figma and these files disagree, these files win and Figma is fixed.

| File | What it specifies |
|---|---|
| [DESIGN.md](DESIGN.md) | The design system (Session 0): an index to DESIGN-FOUNDATIONS.md (rationale, color, type), DESIGN-COMPONENTS.md (band-scale, components), DESIGN-SHELL.md (app shell) and DESIGN-VOICE.md (copy, critique, handoff) |
| [PROGRESS.md](PROGRESS.md) | Progress, the trend page (29 Oct 2026; it took Home's trend when Home was removed) |
| [LIBRARY.md](LIBRARY.md) | The Recordings library: the list, Select mode and the delete prompts (the 29 Oct 2026 frames) |
| [RECORDINGS-COMPONENTS.md](RECORDINGS-COMPONENTS.md) | The Recordings components: Recording row, Select bar, Confirm delete, Transcript row, Timeline, Cursor readout (split from DESIGN-COMPONENTS.md §5) |
| [STUDIO.md](STUDIO.md) | The reading (Session 2, as Studio; the page is Recordings since 29 Oct 2026) |
| [COMPARE.md](COMPARE.md) | Compare, two takes side by side (split from STUDIO.md) |
| [READING-STATES.md](READING-STATES.md) | The reading's states: loading, analyzing, failed, older analysis, missing id, warnings, no audio, low confidence (split from STUDIO.md) |
| [TRANSCRIPT-EDITING.md](TRANSCRIPT-EDITING.md) | Correcting the reading's words in place: click to type, Edit on touch, the changed-word underline and Whisper heard, Re-analyze with your words |
| [PRACTICE.md](PRACTICE.md) | Practice (Session 3): the live gauge's rules, contour exercises, the primary action per screen |
| [PRACTICE-SCREENS.md](PRACTICE-SCREENS.md) | Practice's screens on the 29 Oct 2026 frames: Idle, Take settings, Waiting, Running, Recap, Blocked |
| [PRACTICE-COMPONENTS.md](PRACTICE-COMPONENTS.md) | Practice's component classes (ActionBar, LiveGauge, Transport, TakeSettings, …) |
| [PRACTICE-RESONANCE.md](PRACTICE-RESONANCE.md) | Practice without the saved resonance: today's session always drills Pitch glide, the resonance cues, Resonance target's targets, the Experimental labels, the saved take's card |
| [SETTINGS.md](SETTINGS.md) | Settings and first run (Session 4) |
| [SYSTEM-STATES.md](SYSTEM-STATES.md) | Notices, undo, sheets, empty states and the shell (Session 5) |
| [FIGMA.md](FIGMA.md) | How the Figma files are organized and how they map to these files |

## Rollout

The redesign ships surface by surface. For a redesigned surface the spec leads and the code follows.

- A PR that changes a redesigned surface's behavior amends the spec in the same PR.
- Old and new CSS coexist during the rollout. Each surface PR deletes the old CSS rules that surface stops using.
- Every value in the design system is a CSS custom property in [`src/vocal_analyzer/web/static/tokens.css`](../../../src/vocal_analyzer/web/static/tokens.css), beside the shipped tokens. `docs/design/design-system.md` maps the shipped names to the redesign names.
- The CSS pipeline is unchanged: component classes are written in `web/ui-src/input.css` and compile to `src/vocal_analyzer/web/static/dist/app.css`. The Design System's "bundle.css" is a canvas file; the repo has no file of that name.

**End state.** When the last surface ships, DESIGN.md and its three section files fold into `docs/design/design-system.md`, and this folder is deleted.

## Class names

Redesigned components use the `va-` BEM names from the Figma library and the Design System (#899 decision 6):

- `va-<surface>` is a surface root: `.va-progress`, `.va-studio` (the Recordings page keeps its code name), `.va-practice`, `.va-settings`.
- `va-<component>` is a component: `.va-row`, `.va-band-scale`, `.va-header`.
- `__element` is a part of a component (`.va-header__title`) and `--modifier` a variant (`.va-btn--primary`).
- The canvases' page-level prefixes (`hm-`, `st-`, `fr-`, `pr-`) are not used in the app. Figma's `.pr-status` shipped as `.va-status-pill`.
- Three components shipped before the BEM rule reached their inner parts: the band-scale (`.bs-*`), the live gauge's plot (`.lg-*`) and the status pill (`data-status` in place of modifiers). Keep those names; renaming them is a PR of its own, with its tests.

### Component → class

A row marked *planned* has not shipped yet: its names come from the Design System's component READMEs and land with the component's first consumer, which adds anything new here. Every other row is what `web/app/components/` builds today. State classes (`.is-current`) and data attributes (`data-metric`, `data-status`) are listed where a component uses them.

| Component | Root class | Variant modifiers | Parts |
|---|---|---|---|
| AllMeasurements (Recordings reading) | `.va-measures` (`#studio-measurements`) | | `__head`, `__back`, `__family` (`data-family`), `__scale`, `__list`, `__charts`, `__chart`, `__chart-title`; rows `.va-measure` (`data-metric`, `data-lead`) with `__name`, `__value`, `__note`, `__detail`; charts `.va-chart` with `__grid`, `__axis`, `__tick`, `__name`, `__dot`, `__median`, `__label`, `__bar`, `__value` |
| BandLane (charts) | `.va-band-lane` (SVG group) | | `__fill`, `__edge` |
| BandScale | `.va-band-scale` (`data-size`: `inline`, `standing`, `hero`; `data-metric`) | | `.bs-head`, `.bs-title` (the label and its ExplainControl, when it has one), `.bs-label`, `.bs-value`, `.bs-track`, `.bs-rail`, `.bs-band`, `.bs-connector` (`data-status`), `.bs-dot` (`data-confidence="low"`: hollow; `.bs-dot--older`: Compare's older take at `--chart-older-take-alpha`), `.bs-edge` (`.bs-edge--low`), `.bs-overflow`; a low-confidence value adds the neutral Chip "Lower confidence" |
| BandEditor (Settings) | `.va-band-editor` (`data-metric`), around a hero `.va-band-scale` | | `__head`, `__name`, `__detail`, `__ref` (the profile's band as an outline), `__handle` (`role="slider"`), `__last`, `__note`; the two fields `.va-band-fields` with `__to` |
| Brand mark | `.va-mark` | | |
| Button | `.va-btn` | `--primary`, `--secondary`, `--quiet`, `--icon`, `--dense`; `--circle` *planned* | |
| ChartLegend | `.va-legend` (`data-metric`) | | `__item`, `__sample` (`--line`, `--dashed`, `--lane`; Compare's `--older`, `--dot`, `--older-dot`, the older ones at `--chart-older-take-alpha`) |
| ChartTrend | `.va-trend-chart` (SVG, `data-metric`) | | `__baseline`, `__value`, `__date` (`--end`), `__line` (`--recordings`, `--practice`), `__dot` (`--recordings`, `--practice`, `--latest`; `data-overflow`) |
| Chip | `.va-chip` (neutral when unmodified, as the header's Offline chip) | `--in`, `--near`, `--out`, `--error`, `--pitch`, `--resonance`, `--expressiveness` | `__dot`; an optional trailing icon (the choice chip's chevron) |
| Compare (Recordings) | `.va-compare` (`#studio-compare`) | | `__head`, `__title`, `__close`, `__transport` (a Segmented and a transport-only Player), `__overlay`, `__canvas`, `__moved`, `__row` (`data-metric`), `__method` |
| ConfirmSheet | `.va-confirm`, inside a Sheet | | `__actions`; title and body are the Sheet's `__title` and `__body` |
| Delta | `.va-delta` | `--toward`, `--away`, `--steady`, `--inside`, `--plain` | `__glyph` |
| EmptyState | `.va-empty` | | `__title`, `__body`, `__note` |
| ExplainControl | `.va-explain` | `--word` | |
| ExplainSheet | `.va-explain-sheet`, inside a Sheet | | `__dot` (`--<metric>`), `__section`, `__links`; evidence block `.va-evidence` (`__strip`, `__step` with `data-tier` and `data-lit`, `__label`, `__sentence`); conditions `.va-conditions` *planned* |
| Header (phones, under 640 px) | `.va-header` (`data-state`: `rest`, `scrolled`, `back`, `running`) | | `__inner`, `__left`, `__brand`, `__back` (on a `.va-btn`), `__back-text`, `__title`, `__slot`, `__right`, `__actions`; `.va-wordmark` |
| ListRow | `.va-row` (`data-row-state`: `done`, `uploading`, `queued`, `analyzing`, `failed`, `cancelled`, `practice`, `practice-day`), in a `.va-rows` list | | `__main`, `__name`, `__caption`, `__status`, `__reason`, `__pick`, `__value`, `__num` (`data-status`), `__progress`, `__bar`, `__pct`, `__retry`, `__end` |
| LiveGauge | `.va-gauge` (`data-metric`, `data-status`, `data-voiced`, `data-phase`: `idle`, `armed` from Start until the first reading, `live`; `--lg-now` is the now position) | `--light-in` *planned*; Glance and Blind are set by the page (`.va-practice[data-fb]`, and `data-peek` during a peek) | `__readout`; plot parts `.lg-plot`, `.lg-zone` (`data-inside`), `.lg-target` (`data-status`), `.lg-edge`, `.lg-trace`, `.lg-trace-line`, `.lg-guide`, `.lg-marker` (`data-overflow`), `.lg-spread`, `.lg-center`, `.lg-ribbon` (`data-inside`), `.lg-ribbon-center`, `.lg-overflow`, `.lg-value`, `.lg-unit` |
| Notice | `.va-notice`; a notice about the app sits in a `.va-app-notice` slot, Practice's in `.va-practice__notices` and Recordings' in `.va-studio-notices` | `--progress`, `--warning`, `--error`, `--offline`, `--finished` | `__icon`, `__text`, `__title`, `__caption`, `__body` (a row of buttons in it is `__controls`), `__actions` (each action Secondary unless it says Primary or Quiet) |
| NumberInput | `.va-field` (an invalid value sets `aria-invalid` on the input) | | `__label`, `__box`, `__input`, `__unit`, `__message`; a band's two fields `.va-band-fields` |
| Player (Recordings reading) | `.va-player`: the Transport card from 640 px, the strip docked above the TabBar below it | | `__play`, `__actions` (`__speed`), `__track`, `__scrub` (`role="slider"`), `__rail`, `__fill`, `__knob`, `__times` (`__now`, `__total`) |
| Practice components | the rows for Practice's components (ActionBar, LiveGauge, Transport, TakeSettings, …) are in [PRACTICE-COMPONENTS.md](PRACTICE-COMPONENTS.md) | | |
| RadioOption | `.va-radio` in a `.va-radio-group` (`role="radiogroup"`) | `.va-radio-group--rows` (plain rows in one card) | `__mark`, `__text`, `__label`, `__caption`, `__preview` |
| Reading (Recordings) | `.va-reading` | | `__head` (`__title` with `__name` and `__when`, and `__actions` with `data-place="head"`), `__headline`, `__provenance`, `__heroes`, `__references`, `__quality`, `__quality-title`; on a phone the actions render again at the end of the page in `.va-reading__end` (`data-place="end"`) |
| SaveStatus | `.va-save` (`data-state`: `idle`, `saving`, `saved`, `failed`) | | `__effect` |
| SectionHeader | `.va-section-header` | | `__text`, `__title` (the title and its ExplainControl, when it has one), `__controls`; title `.va-section` |
| SearchField | `.va-search` (`role="search"`) | | `__input` |
| Segmented | `.va-seg` | | `__btn` (`aria-pressed`) |
| Select | `.va-select` in a `.va-select-box`, inside a `.va-field` with its `__label` | | the chevron is the box's `.va-icon` |
| Sheet | `.va-sheet` in a `.va-sheet-layer` over `.va-scrim` | `--anchored` (the desktop popover) | `__handle`, `__header`, `__title`, `__caption`, `__body`, `__actions` (stacked buttons, the Primary first); the analyzer download consent is `.va-consent` with its facts in `.va-consent__facts` |
| Sidebar (640 px and wider) | `.va-sidebar`, an `aside`; `--sidebar-w` is 240 px from 1280 px and 64 px below it or under `html[data-take]` (from Start until Stop) | | `__brand` (a link to Practice), `__nav` (`aria-label="Main"`), `__link` (current link `.is-current` and `aria-current="page"`; Help is `__help`), `__label` (not drawn when collapsed), `__foot` (Help, the Offline chip, the theme toggle) |
| Skeleton | `.va-skeleton` | | `__standing`, `__row`, `__chart` |
| StartChoice (first run) | `.va-start-choice` (one button, named by its title and described by its caption) | | `__icon`, `__text`, `__title`, `__caption` |
| Standing | `.va-standing` (`data-metric`) | | a standing-size BandScale and a Delta |
| StatCell | `.va-stat` | | `__label`, `__value` (`.va-num`), `__caption` |
| StandingsRow | `.va-standings` | | |
| Stepper | `.va-stepper` (an `ol`; the current step has `aria-current="step"`; steps before the current one are done unless the caller says which are) | | `__step` (`data-state`: `done`, `current`, `upcoming`), `__segment` (done in ink, current in text.3, upcoming in surface.2), `__label` |
| SummaryRow (Settings) | `.va-summary` (a section with the section's id) | | `__head` (the `h2`), `__toggle` (`aria-expanded`; `--link` for Help, Privacy and Benchmarks), `__text`, `__line` (the sentence), `__body` |
| TabBar (phones, under 640 px) | `.va-tabbar`, a `nav` (`aria-label="Main"`) of four links | | tabs `.va-tab` (`__icon`, `__label`; the current one `.is-current` and `aria-current="page"`) |
| Timeline (Recordings reading, desktop) | `.va-timeline`: a SectionHeader with an ExplainControl, the caption `__caption` in its title row, Zoom out and Zoom in (icon Buttons) and Zoom (a Segmented), then `__plot` with the canvas lanes and the Cursor readout | | `#timeline-canvas`; `__readout` (`hidden` until the pointer is on the lanes): `__readout-line` (`data-state` on the pitch line), `__readout-time`, `__readout-word`, `__readout-name`, `__readout-value`, `__readout-status` |
| Transcript (Recordings reading) | `.va-transcript`: a SectionHeader with the count caption, then the rows `__rows` (`data-collapsed` while a phone shows the first rows that count to six, a "No words" row as half) and `__all` (Show all N rows) | | each row `.va-trow` (`data-kind`: `phrase`, `no-words`; `data-beyond` past the rows a collapsed phone list shows; `.is-playing`): `__time` (a button that plays from the phrase), `__share` (`__pct`, `__bar`, `__fill`), `__words` (`--none` for No words), `__word` (`.is-outside`, `.is-current`) |
| UndoBar | `.va-undo`; in a row's place, `.va-undo--row` inside a `.va-undo-slot` list item | `--row` | `__text`, `__life` |
| Waveform | `.va-waveform` (decorative, `aria-hidden`) | | `__bar` |
| WeekHeading (Recordings library) | `.va-week` | | `__heading`, `__range`, `__rows` |

Shared classes that belong to no single component (all *planned* except `.va-icon`, `.va-page`, `.va-section`, `.va-body`, `.va-caption` and `.va-card`, which shipped with Settings):

- Root and figures: `.va` (the app root), `.va-num` (tabular figures), `.va-unit`.
- Type roles: `.va-live`, `.va-hnum`, `.va-page` (page title), `.va-section`, `.va-body`, `.va-caption`, `.va-label`, `.va-link`.
- Color text: `.va-metric-pitch`, `.va-metric-resonance`, `.va-metric-expressiveness`; `.va-status-in`, `.va-status-near`, `.va-status-out` (status ink on text, distinct from the `.va-status-pill`).
- `.va-card` (a card surface), and `.va-icon`, which shipped with its size set by the SVG's `width` and `height` rather than `--20` / `--18` modifiers.

A component the library adds later gets a row here in the PR that adds it, and a planned row loses its mark in the PR that ships it.

### Token names that differ from Figma

Four of the design system's names are already taken. Tailwind emits theme variables with three of them, and its utilities read them (`.rounded-sm` reads `--radius-sm`); `tokens.css` is unlayered, so it would override Tailwind's `@layer theme` values. The shipped tokens use the fourth. These four are prefixed in `tokens.css`, and the names they collide with keep their values:

| Figma / brief name | Value | Name in `tokens.css` | Clashes with |
|---|---|---|---|
| `radius/sm` (`--radius-sm`) | 8px | `--va-radius-sm` | Tailwind `--radius-sm` 4 px, used by `.rounded-sm` |
| `radius/xs` (`--radius-xs`) | 3px | `--va-radius-xs` | Tailwind default `--radius-xs` |
| brief `--font-sans` | "Atkinson Hyperlegible Next", system-ui, sans-serif | `--va-font-sans` | Tailwind `--font-sans` (feeds `html`'s default family) |
| `line` (`--line`) | #36353F dark, #D6D3DE light | `--va-line` | shipped `--line` (#262C38 dark, #DED8CB light), read by the old borders, rules and chart axes until their last consumer goes |

No other redesign name matches a shipped `tokens.css` name, a custom property in `web/ui-src/` or a Tailwind theme variable (audited 2026-10-25, #934). `--text-*`, `--shadow-*`, `--tracking-*` and `--ease` stay out of `@theme` so Tailwind generates no utilities from them.
