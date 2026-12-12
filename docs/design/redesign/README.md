# Redesign spec

This folder holds the spec for the redesigned web UI. It was imported on 2026-10-24 from the Claude Design project, which is now frozen; from that date this folder is the master copy. The original design project and design system are frozen references. Figma pictures the spec ([Figma](FIGMA.md) maps the library to it): when Figma and these files disagree, these files win and Figma is fixed.

| File | What it specifies |
|---|---|
| [Design system](DESIGN.md) | The design system: index to Design foundations (rationale, color, type), Core components (band-scale, components), App shell, and Voice and copy |
| [Progress](PROGRESS.md) | Progress: trend page over pitch, resonance, expressiveness, and similarity |
| [Recordings library](LIBRARY.md) | Recordings library: list, grouping, search, filter, Select mode, and delete confirmation |
| [Recordings components](RECORDINGS-COMPONENTS.md) | Recordings components: Recording row, Transcript row, Timeline, Cursor readout, Play bar, Select bar, Confirm delete |
| [Recordings reading](STUDIO.md) | Recordings reading: desktop and phone readings, transcript, timeline, and All measurements |
| [Compare](COMPARE.md) | Compare: two recordings side by side |
| [Reading states](READING-STATES.md) | Reading states: loading, analyzing, failed, older analysis, missing ID, warnings, no audio, low confidence |
| [Pending reading](PENDING-READING.md) | Pending reading panel for a Practice take still analyzing or failed |
| [Transcript editing](TRANSCRIPT-EDITING.md) | In-place transcript editing, confidence underlines, "Whisper heard" restore, and re-analysis with edited words |
| [Practice](PRACTICE.md) | Practice rules: live gauge, contour exercises, guided sessions, and primary actions |
| [Practice screens](PRACTICE-SCREENS.md) | Practice screens: Idle, Take settings, Waiting, Running, Recap, Blocked |
| [Practice components](PRACTICE-COMPONENTS.md) | Practice components, states, and controls |
| [Practice resonance](PRACTICE-RESONANCE.md) | Practice resonance cues, Experimental labels, and the saved-take card |
| [Practice implementation](PRACTICE-IMPLEMENTATION.md) | Practice slice rollout status and remaining implementation items |
| [Settings and first run](SETTINGS.md) | Settings, auto-save, target band editors, storage/backup, analyzer install, and first run |
| [System states](SYSTEM-STATES.md) | Notices, undo bar, confirm sheets, analyzer consent, microphone states, offline/server errors, and shell rules |
| [Figma](FIGMA.md) | Private Figma file map to these specifications |

## Rollout

The redesign ships surface by surface. For a redesigned surface the spec leads and the code follows.

- A PR that changes a redesigned surface's behavior amends the spec in the same PR.
- The [design system](../design-system.md) describes the CSS custom properties. The app builds and ships the component stylesheet, and the design canvas uses an export.

**End state.** When the last surface ships, the redesign design system folds into the [design system](../design-system.md), and the rollout spec is retired.

## Naming convention

Redesigned components use `va-` BEM names (redesign decision 6):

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
