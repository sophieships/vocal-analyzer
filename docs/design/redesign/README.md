# Redesign spec

This folder holds the spec for the redesigned web UI. It was imported on 2026-10-24 from the Claude Design project, which is now frozen; from that date this folder is the master copy. The original design project and design system are frozen references. Figma pictures the spec ([Figma](FIGMA.md) maps the library to it): when Figma and these files disagree, these files win and Figma is fixed.

| File | What it specifies |
|---|---|
| [Design system](DESIGN.md) | The design system (Session 0): an index to Design foundations (rationale, color, type), Core components (band-scale, components), App shell (app shell) and Voice and copy (copy, critique, handoff) |
| [Progress](PROGRESS.md) | Progress, the trend page (29 Oct 2026; it took Home's trend when Home was removed) |
| [Recordings library](LIBRARY.md) | The Recordings library: the list, Select mode and the delete prompts (the 29 Oct 2026 frames) |
| [Recordings components](RECORDINGS-COMPONENTS.md) | The Recordings components: Recording row, Select bar, Confirm delete, Transcript row, Timeline, Cursor readout (split from Core components §5) |
| [Recordings reading](STUDIO.md) | The reading (Session 2, as Studio; the page is Recordings since 29 Oct 2026) |
| [Compare](COMPARE.md) | Compare, two takes side by side (split from Recordings reading) |
| [Reading states](READING-STATES.md) | The reading's states: loading, analyzing, failed, older analysis, missing id, warnings, no audio, low confidence (split from Recordings reading) |
| [Transcript editing](TRANSCRIPT-EDITING.md) | Correcting the reading's words in place: click to type, Edit on touch, the changed-word underline and Whisper heard, Re-analyze with your words |
| [Practice](PRACTICE.md) | Practice (Session 3): the live gauge's rules, contour exercises, the primary action per screen |
| [Practice screens](PRACTICE-SCREENS.md) | Practice's screens on the 29 Oct 2026 frames: Idle, Take settings, Waiting, Running, Recap, Blocked |
| [Practice components](PRACTICE-COMPONENTS.md) | Practice's components, their states and their controls |
| [Practice resonance](PRACTICE-RESONANCE.md) | Practice without the saved resonance: today's session always drills Pitch glide, the resonance cues, Resonance target's targets, the Experimental labels, the saved take's card |
| [Settings and first run](SETTINGS.md) | Settings and first run (Session 4) |
| [System states](SYSTEM-STATES.md) | Notices, undo, sheets, empty states and the shell (Session 5) |
| [Figma](FIGMA.md) | How the Figma files are organized and how they map to these files |

## Rollout

The redesign ships surface by surface. For a redesigned surface the spec leads and the code follows.

- A PR that changes a redesigned surface's behavior amends the spec in the same PR.
- Old and new CSS coexist during the rollout. Each surface PR deletes the old CSS rules that surface stops using.
- Every value in the design system is a CSS custom property alongside the shipped tokens. The [design system](../design-system.md) maps the shipped names to the redesign names.
- The app builds and ships the component stylesheet. The design canvas uses an export.

**End state.** When the last surface ships, the redesign design system folds into the [design system](../design-system.md), and the rollout spec is retired.

## Naming convention

Redesigned components use `va-` BEM names (#899 decision 6):

- `va-<surface>` is a surface root: `.va-progress`, `.va-studio` (the Recordings page keeps its code name), `.va-practice`, `.va-settings`.
- `va-<component>` is a component: `.va-row`, `.va-band-scale`, `.va-header`.
- `__element` is a part of a component (`.va-header__title`) and `--modifier` a variant (`.va-btn--primary`).
- The canvases' page-level prefixes (`hm-`, `st-`, `fr-`, `pr-`) are not used in the app. Figma's `.pr-status` shipped as `.va-status-pill`.
- Three components shipped before the BEM rule reached their inner parts: Band-scale (`.bs-*`), the Live gauge plot (`.lg-*`) and Status pill (`data-status` in place of modifiers). Keep those names; renaming them is a PR of its own, with its tests.

### Code Connect

Refer to library components by their Figma names. Each linked component's
`.figma.ts` template sits beside its implementation in `web/app/` and uses that
name in lowercase with spaces and slashes written as hyphens. Dev Mode uses the
template to show the builder call or markup. The component's description gives
its name.

### Token names that differ from Figma

Four custom properties keep the `va-` prefix used by the web app's components.

| Figma / brief name | Value | Name in `tokens.css` |
|---|---|---|
| `radius/sm` | 8 px | `--va-radius-sm` |
| `radius/xs` | 3 px | `--va-radius-xs` |
| `--font-sans` | "Atkinson Hyperlegible Next", system-ui, sans-serif | `--va-font-sans` |
| `line` | #36353F dark, #D6D3DE light | `--va-line` |
