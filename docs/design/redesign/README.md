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

Four of the design system's names are already taken. Tailwind emits theme variables with three of them, and its utilities read them (`.rounded-sm` reads `--radius-sm`); `tokens.css` is unlayered, so it would override Tailwind's `@layer theme` values. The shipped tokens use the fourth. These four are prefixed in `tokens.css`, and the names they collide with keep their values:

| Figma / brief name | Value | Name in `tokens.css` | Clashes with |
|---|---|---|---|
| `radius/sm` (`--radius-sm`) | 8px | `--va-radius-sm` | Tailwind `--radius-sm` 4 px, used by `.rounded-sm` |
| `radius/xs` (`--radius-xs`) | 3px | `--va-radius-xs` | Tailwind default `--radius-xs` |
| brief `--font-sans` | "Atkinson Hyperlegible Next", system-ui, sans-serif | `--va-font-sans` | Tailwind `--font-sans` (feeds `html`'s default family) |
| `line` (`--line`) | #36353F dark, #D6D3DE light | `--va-line` | shipped `--line` (#262C38 dark, #DED8CB light), read by the old borders, rules and chart axes until their last consumer goes |

No other redesign name matches a shipped `tokens.css` name, a custom property in `web/ui-src/` or a Tailwind theme variable (audited 2026-10-25, #934). `--text-*`, `--shadow-*`, `--tracking-*` and `--ease` stay out of `@theme` so Tailwind generates no utilities from them.
