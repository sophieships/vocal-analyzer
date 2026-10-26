# Redesign spec

This folder holds the spec for the redesigned web UI. It was imported on 2026-10-24 from the Claude Design project, which is now frozen; from that date this folder is the master copy. Figma pictures the spec ([FIGMA.md](FIGMA.md) maps the library to it): when Figma and these files disagree, these files win and Figma is fixed.

| File | What it specifies |
|---|---|
| [DESIGN.md](DESIGN.md) | The design system (Session 0): an index to DESIGN-FOUNDATIONS.md (rationale, colour, type), DESIGN-COMPONENTS.md (band-scale, components, app shell) and DESIGN-VOICE.md (copy, critique, handoff) |
| [HOME.md](HOME.md) | Home (Session 1) |
| [STUDIO.md](STUDIO.md) | Studio library, reading and compare (Session 2) |
| [PRACTICE.md](PRACTICE.md) | Practice (Session 3) |
| [SETTINGS.md](SETTINGS.md) | Settings and first run (Session 4) |
| [SYSTEM-STATES.md](SYSTEM-STATES.md) | Notices, undo, sheets, empty states and the shell (Session 5) |
| [FIGMA.md](FIGMA.md) | How the Figma files are organised and how they map to these files |

## Rollout

The redesign ships surface by surface. For a redesigned surface the spec leads and the code follows.

- A PR that changes a redesigned surface's behaviour amends the spec in the same PR.
- Old and new CSS coexist during the rollout. Each surface PR deletes the old CSS rules that surface stops using.
- Every value in the design system is a CSS custom property in [`src/vocal_analyzer/web/static/tokens.css`](../../../src/vocal_analyzer/web/static/tokens.css), beside the shipped tokens. `docs/design/design-system.md` maps the shipped names to the redesign names.
- The CSS pipeline is unchanged: component classes are written in `web/ui-src/input.css` and compile to `src/vocal_analyzer/web/static/dist/app.css`. The Design System's "bundle.css" is a canvas file; the repo has no file of that name.

**End state.** When the last surface ships, DESIGN.md and its three section files fold into `docs/design/design-system.md`, and this folder is deleted.

## Class names

Redesigned components use the `va-` BEM names from the Figma library and the Design System (#899 decision 6):

- `va-<surface>` is a surface root: `.va-home`, `.va-studio`, `.va-practice`, `.va-settings`.
- `va-<component>` is a component: `.va-row`, `.va-bs`, `.va-header`.
- `__element` is a part of a component (`.va-bs__dot`) and `--modifier` a variant (`.va-btn--primary`, `.va-bs--hero`).
- Figma's `.pr-status` is renamed `.va-status`. The canvases' page-level prefixes (`hm-`, `st-`, `fr-`, `pr-`) are not used in the app.

### Component → class

Taken from the Design System's component READMEs and the class names in its component stylesheet. State classes (`.is-current`, and `.is-focused` for specimens only) and data attributes (`data-metric`, `data-status`) are listed where a component uses them.

| Component | Root class | Variant modifiers | Parts |
|---|---|---|---|
| Assessment (Practice) | `.va-assess` (kept from the practice drafts) | | |
| BandScale | `.va-bs` (`data-metric`, `data-status`) | `--inline`, `--standing`, `--hero`; `--on-page` (on `--surface-0`); `--ref` (standing with reference underlay) | `__track`, `__rail`, `__ref`, `__band`, `__gap`, `__dot`, `__edge`, `__words`; status phrase `.va-bs-status` |
| Button | `.va-btn` | `--primary`, `--secondary`, `--quiet`, `--icon`, `--circle`, `--dense` | |
| Chip | `.va-chip` (neutral when unmodified, as the header's Offline chip) | `--in`, `--near`, `--out`, `--error`, `--pitch`, `--resonance`, `--expressiveness` | `__dot` |
| ConfirmSheet | `.va-confirm` | | `__title`, `__actions` |
| Delta | `.va-delta` | `--toward`, `--away`, `--steady` | |
| EmptyState | `.va-empty` | | |
| ExplainControl | `.va-explain` | `--word` | |
| ExplainSheet | `.va-sheet` (`data-metric`) | | `__head`, `__title`, `__actions`; evidence block `.va-evidence` (`__head`, `__tier`), tier strip `.va-tier`, `.va-tier-ends`; conditions `.va-conditions` |
| Brand mark | `.va-mark` | | |
| Header | `.va-header` (`data-state`: `rest`, `scrolled`, `back`, `running`) | | `__inner`, `__left`, `__brand`, `__back`, `__back-text`, `__title`, `__slot`, `__right`, `__actions`; `.va-wordmark`; `.va-nav` with `__link` (current link `.is-current`) |
| ListRow | `.va-row` | | `__value`, `__end`, `__progress` |
| LiveGauge | `.va-gauge` (`data-metric`, `data-status`) | `--glance`, `--light-in` | `__readout`, `__status`, `__foot`; SVG parts `.zone`, `.trace`, `.guide`, `.marker`, `.ref1`–`.ref3`, `.tick`, `.word` |
| Notice | `.va-notice` | `--progress`, `--warning`, `--error`, `--offline` | `__title`, `__actions`, `__bar` |
| NumberInput | `.va-field` | `--error` | `__unit`; message `.va-field-msg`; a band's two fields `.va-band-fields` |
| SectionHeader | `.va-section-header` | | title `.va-section` |
| Segmented | `.va-seg` | | `__btn` (`aria-pressed`) |
| Select | `.va-select` | | |
| Skeleton | `.va-skeleton` | | |
| Standing | `.va-standing` (`data-metric`) | | `__head`, `__label`, `__delta` |
| StandingsRow | `.va-standings` | `--stack` (phone) | |
| Status pill (Practice) | `.va-status` (was `.pr-status`) | `--in`, `--near`, `--out` (were `.pr-in`, `.pr-near`, `.pr-out`) | |
| Switch | `.va-switch` | | `__knob`; label `.va-switch-label` |
| TabBar (phone) | `.va-tabbar` | | tabs `.va-tab` (`--practice`, `__circle`, `.is-current`) |
| UndoBar | `.va-undo` | | `__life` |

Shared classes that belong to no single component:

- Root and figures: `.va` (the app root), `.va-num` (tabular figures), `.va-unit`.
- Type roles: `.va-live`, `.va-hnum`, `.va-page` (page title), `.va-section`, `.va-body`, `.va-caption`, `.va-label`, `.va-link`.
- Colour text: `.va-metric-pitch`, `.va-metric-resonance`, `.va-metric-expressiveness`; `.va-status-in`, `.va-status-near`, `.va-status-out` (status ink on text, distinct from the `.va-status` pill).
- `.va-card` (a card surface) and `.va-icon` with `--20`, `--18`.

A component the library adds later gets a row here in the PR that adds it.

### Token names that differ from Figma

Four of the design system's names are already taken. Tailwind emits theme variables with three of them, and its utilities read them (`.rounded-sm` reads `--radius-sm`); `tokens.css` is unlayered, so it would override Tailwind's `@layer theme` values. The shipped tokens use the fourth. These four are prefixed in `tokens.css`, and the names they collide with keep their values:

| Figma / brief name | Value | Name in `tokens.css` | Clashes with |
|---|---|---|---|
| `radius/sm` (`--radius-sm`) | 8px | `--va-radius-sm` | Tailwind `--radius-sm` 4 px, used by `.rounded-sm` |
| `radius/xs` (`--radius-xs`) | 3px | `--va-radius-xs` | Tailwind default `--radius-xs` |
| brief `--font-sans` | "Atkinson Hyperlegible Next", system-ui, sans-serif | `--va-font-sans` | Tailwind `--font-sans` (feeds `html`'s default family) |
| `line` (`--line`) | #36353F dark, #D6D3DE light | `--va-line` | shipped `--line` (#262C38 dark, #DED8CB light), read by the old borders, rules and chart axes until their last consumer goes |

No other redesign name matches a shipped `tokens.css` name, a custom property in `web/ui-src/` or a Tailwind theme variable (audited 2026-10-25, #934). `--text-*`, `--shadow-*`, `--tracking-*` and `--ease` stay out of `@theme` so Tailwind generates no utilities from them.
