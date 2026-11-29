# Web design system

The web UI (Practice / Recordings / Progress / Settings) is **strict TypeScript ES modules built by Vite** (`web/app/`), styled with **Tailwind CSS v4 compiled to a committed
bundle** plus a small layer of design tokens and component classes. This doc
covers the tokens, theming, components, fonts, and the build. The behavioral
contracts (preferences, the UI catalog, the canonical-default-metric rule) are
summarized in `AGENTS.md` and specified in `presentation-policy.md`.

## Surfaces & rendering

- Four hash routes — `#practice` (the default), `#recordings`, `#progress`,
  `#settings` (plus `#benchmarks`, which only Settings links to) — toggled by
  `web/app/studio/app.ts` (`ROUTES`, `studio/routes.ts`). `#studio` and `#analyze`,
  Recordings' old routes, are rewritten to `#recordings` with their argument, and
  `#home` to `#practice`, with `history.replaceState`. `practice.ts`, `progress.ts`
  and `settings.ts` activate on their route via a `hashchange` listener; the
  Recordings view's content is rendered by `studio/studio.ts` (`studio.render`),
  which `studio/app.ts` calls when a result loads.
- **The shell** (`web/app/shell.ts`): a sidebar from 640 px (`components/sidebar.ts`,
  240 px from 1280 px, 64 px below that and while a take is in progress) and, under
  640 px, the phone header (`components/header.ts`) with the four-tab bar
  (`components/tab-bar.ts`). `docs/design/redesign/DESIGN-SHELL.md` §6 is the spec.
- **Progress** (`progress.ts`) draws the trend (`progress/trend.ts`).
- DOM is built with `createElement` / `textContent` / `setAttribute` rather than
  raw-HTML setters.

## Accessibility

The web UI targets WCAG 2.2 AA. Chromium end-to-end tests scan Practice,
Recordings, Progress, Settings, a saved analysis, and an open sheet with axe,
including its WCAG 2.2 AA target-size rule. Serious and critical findings fail
the scans. Keyboard tests check sheet focus
and timeline seeking. Review keyboard access, visible focus, and screen reader
behavior when changing a surface.

## Design tokens

`src/vocal_analyzer/web/static/tokens.css` defines CSS custom properties on
`:root` (dark, the default) and `[data-theme="light"]`. Tokens are plain CSS
(not Tailwind `@theme`) so they are never tree-shaken. Groups:

- **Surfaces / lines:** `--ink` (page), `--raise` (raised), `--line` /
  `--line-2` (hairlines).
- **Text:** `--chalk` (primary), `--fog` (secondary), `--fog-2` (dim labels).
- **Signal:** `--amber-fill` / `--amber-ink` / `--amber-deep` (primary action),
  `--mint*` (on-target), `--rust` (off / error), `--azure`. Traces, markers and
  band edges drawn on the page use the `-ink` steps (`--amber-ink`,
  `--mint-ink`) or `--fog-2`, which reach 3:1 on `--ink` in both themes; the
  `-fill` steps are for fills behind text. Prescribed targets and reference
  numbers are neutral (`--fog-2`, `--fog`), never mint.
- **Formant tracks:** `--f1` / `--f2` / `--f3` (timeline + vowel space).
- **Gender classification:** `--class-masculine` / `--class-androgynous` /
  `--class-feminine` (classification text; AA on `--ink` and `--raise` in both
  themes).
- **Atmosphere:** `--glow`, `--grain`, `--vignette`.

Use tokens via `var(--…)` (or the Tailwind utilities that map to them); don't
hardcode hex values in JS or component CSS.

### Redesign tokens

The same file holds the redesign tokens below the shipped ones: surfaces,
text, accent, error, status, metric, reference, gauge and shadow colors per
theme, and space, radius, frame, band-scale, chart, motion and type tokens on
`:root`. `docs/design/redesign/` specifies them, and its README lists the three
names prefixed with `va-` to avoid Tailwind's theme variables (`--va-radius-sm`,
`--va-radius-xs`, `--va-font-sans`). Figma `line` is `--va-line`.

Old and new tokens coexist during the rollout, and each surface PR deletes the
old rules it stops using. `web.shipped_token_reads` counts reads in `web/ui-src/`
and `src/vocal_analyzer/web/static/`. When removing reads, lower the baseline with
`make metrics-baseline` in the same commit. Delete the shipped block from
`tokens.css` when the count reaches zero and the canvas readers have migrated.

Rename map for the surface PRs:

| Shipped | Redesign |
|---|---|
| `--ink` | `--surface-0` |
| `--raise` | `--surface-1` |
| `--chalk` | `--text-1` |
| `--fog` | `--text-2` |
| `--fog-2` | `--text-3` |
| `--amber-ink` / `--amber-fill` | `--accent-ink` / `--accent-fill` (the hue changes from amber to ink) |
| `--rust` | `--error-ink` |
| `--mint-ink` / `--mint` | `--status-in-ink` / `--status-in-fill` |
| `--class-*` | none: no surface draws the reference ranges |
| `--line` | `--va-line` |

`--line-2`, `--amber-deep`, `--azure`, `--f1` to `--f3`,
`--glow`, `--grain`, `--vignette` and `--font-mono` have no direct successor.
Benchmarks uses redesign tokens for its stylesheet, canvas charts, and inline
styles. Benchmark outcomes use `--status-in-*` for pass, `--status-near-*` for
warn, and `--status-out-*` for fail. The results table uses neutral text for the
classification labels. The other canvas readers (`studio/timeline.ts` and
`compare.ts`) migrate with their surfaces.

## Theming

- `/theme.js` (built from `web/app/theme-init.ts` as a classic script) runs
  **synchronously in `<head>`** to set `data-theme` from `localStorage` (or
  the OS `prefers-color-scheme`) **before first paint**, so there's no flash.
  `theme.toggle()` in `web/app/theme.ts` flips it; the header toggle calls it.
- Every surface follows the toggle. Canvas charts cannot use `var()`, so
  they read the tokens when they draw and draw again on `va-theme-change`.

## Component classes

Component classes live in `web/ui-src/input.css` and the stylesheets it imports, one per
component family or surface part (`controls.css`, `practice-recap.css`), under
`@layer components` (explicit rules, so never tree-shaken) and compile into the bundle:

- **Buttons:** `.btn-amber` (primary) and `.btn-ghost`, each with a `:disabled` state,
  `.icon-btn`. Each screen has one primary action in
  `.btn-amber`; every other action is `.btn-ghost`.
- **Meters / pills:** `.led .seg` (segmented LED meter), `.pill` (status).
- **Settings controls:** `.set-row`, `.set-label`, `.set-help`, `.num`, `.to`,
  `.switch` (toggle), `.seg` (segmented control), `.sel` (select).

A rule that restyles an element whose markup sets the same property with a
utility (the Practice ring's
width over `w-full`, `.hidden` over display utilities) would lose to that
utility from `@layer components`. Those rules sit in `@layer utilities` at the
end of `input.css`, after the generated utilities, where the later rule wins.

Everything else is Tailwind utilities (incl. arbitrary values like
`text-[2.4rem]`), which the compiler tree-shakes by scanning the static
sources.

## Fonts (self-hosted)

`--font-display` is **Archivo**, declared in `@theme` (the only thing kept in `@theme`).
The redesign family is **Atkinson Hyperlegible Next** (SIL OFL 1.1), a
variable font from `@fontsource-variable/atkinson-hyperlegible-next`, read
through `--va-font-sans`. Its face is declared and self-hosted, and no
shipped rule uses it: each redesigned surface applies `--va-font-sans` in its
own PR. The `va-<surface>` classes are already the roots of the live views, so
a rule on them would change the shipped surfaces. The last surface PR removes
Archivo with its last consumers.

Every `@font-face` rule is in `web/ui-src/fonts.css`, except Atkinson
Hyperlegible Next's in `web/ui-src/font-sans.css`, which the user guide's
stylesheet shares; each has `font-display: optional`, and `index.html`
preloads the above-the-fold Archivo files. The
`static/fonts/*.woff2` files are **copied from `node_modules`** by
`web/ui-src/copy-fonts.mjs` (`npm run fonts` / `make fonts`) and committed;
their licenses are in `static/licenses/`. `url()`s resolve relative to the
served bundle at `/dist/app.css`, hence `../fonts/`.

## Build

The bundle `src/vocal_analyzer/web/static/dist/app.css` is a build output,
ignored by git. The Tailwind v4 CLI compiles it from `web/ui-src/input.css`,
which imports the other stylesheets in `web/ui-src/`, and Vite then includes it
in the served build.

- `make web-build` (`npm run build`) — compile the CSS bundle, then run Vite.
  Every build of the front end runs this script: the wheel build
  (`scripts/hatch_build.py`), the Docker frontend stage, the Pages release
  workflow and `make service-install`.
- `make css-watch` — recompile the CSS bundle on change while `make web-dev`
  serves it.
- `make web-install` — install Vite, TypeScript, the Tailwind CLI, and fonts; `make fonts` — re-copy
  the woff2 files.

A server started from a source checkout refuses a build made before a change to
any file in `web/ui-src/`; the error names `make web-build`.

## Where the UI differs from the prototypes

The HTML prototypes in `prototypes/` are the design reference, not a spec to
copy verbatim. PRs #349, #353 and #354 (June 2026) matched the shipped surfaces to
them, except for these deliberate differences:

- **Studio master–detail library** stays (user decision): the prototype's
  single-recording console scales poorly past a handful of takes. Only the
  analysis pane inside the detail view tracks `studio-console.html`.
- **ⓘ inline explainers and the footnote under the spectrum** stay; the
  prototype has neither.
- **Transcript word highlighting during playback, and click-to-seek** stay;
  those PRs only restyled the transcript (left-aligned, 75ch line length,
  legend moved into a ⓘ).
- **Practice ring Pitch/Resonance/Both toggle** stays as per-surface
  customization; the default remains the single pitch ring.
- **No "Welcome back, <name>"** — the app has no identity concept.
- **No per-row play buttons on Home** — "Open in Studio" covers playback
  without loading per-row audio.
- **Substitutions for prototype content the app cannot back:** the practice
  target-band provenance reads "your custom band" / "from your <profile>
  profile" (bands never derive from a
  single reading, so the prototype's "from your 2026.01.05 reading" would be
  a false claim); "clean reps" is omitted (rep detection would invent a
  metric the engine doesn't measure) in favor of time-in-target + in-band
  share; the timeline shades the **resolved target band** (`result.targets`,
  overrides applied) rather than the static feminine reference range the
  prototype hard-coded.

### Timeline smoothing parameters

`studio/timeline.ts` smooths contours in the time domain once at load
(`studio/timeline-math.ts`), then downsamples per frame:

- Pitch: moving median over a **180 ms** window (keeps intonation visible).
- Client-derived dispersion: **450 ms** window (the per-frame series is far
  noisier).
- Unvoiced gaps **≤ 250 ms** bridge by linear interpolation so phrases read
  as one stroke; longer pauses still break the contour.
- Render downsampling: ~one point per **3.5 px** bucket (median per bucket).

### Canvas theming

Canvases can't read `var()` at draw time: `studio/timeline.ts` resolves its palette
from the live tokens via `getComputedStyle` (`refreshPalette()`) and repaints
on the `va-theme-change` event that `web/app/theme.ts` dispatches on every theme
switch. A drift test pins every referenced token to plain hex in both theme
blocks of `tokens.css`. New canvas/SVG surfaces should follow the same
pattern (or stick to `var()`-capable SVG, like the vowel panels and trend
chart do).

## Module build

`src/vocal_analyzer/web/static/index.html` is the page shell and loads
`web/app/main.ts`, which imports the surface modules in their initialization
order. Frontend code is strict TypeScript with explicit imports under
`web/app/`. The one JavaScript module is the generated contract validator
`web/app/application/validators.js`, typed by `validators.d.ts`.

Run `make web-typecheck web-build` after changes. Vite fingerprints application
assets, fonts, workers, the AudioWorklet and the Chart.js chunk the benchmark
page imports on demand. The PWA manifest, icons, the pre-paint `theme.js` and
the package service worker (`/package-service-worker.js`) keep stable public URLs. The build also writes
`shell-manifest.json`, which lists every file with its SHA-256. The generated
`src/vocal_analyzer/web/build/` is shared by FastAPI, Python wheels, Docker,
and root-hosted static previews.
