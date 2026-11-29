# Web design system

The web UI (Practice / Recordings / Progress / Settings) uses strict TypeScript
in `web/app/` and component stylesheets in `web/ui-src/`. Vite bundles both.
The behavioral contracts (preferences, the UI catalog, the canonical-default-metric
rule) are summarized in `AGENTS.md` and specified in `presentation-policy.md`.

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
`:root` (dark, the default) and `[data-theme="light"]`. Use `var(--…)` in
CSS and resolve tokens from the active theme when painting a canvas.

### Redesign tokens

The redesign tokens define surfaces, text, accent, error, status, metric,
reference, gauge and shadow colors per theme, and space, radius, frame,
band-scale, chart, motion and type tokens on `:root`. The
[redesign spec](redesign/README.md) lists the names prefixed with `va-`.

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

`--va-line` also replaces `--line-2` for shared borders. `--amber-deep`,
`--azure`, `--f1` to `--f3`, `--glow`, `--grain`, `--vignette` and
`--font-mono` have no direct successor. The redesign uses flat surfaces and
solid accent fills. Benchmarks uses redesign tokens for its stylesheet, canvas
charts, and inline styles. Benchmark outcomes use `--status-in-*` for pass,
`--status-near-*` for warn, and `--status-out-*` for fail. The results table
uses neutral text for the classification labels. Timeline and Compare share
the redesign palette in `web/app/studio/timeline-palette.ts`.

## Theming

- `/theme.js` (built from `web/app/theme-init.ts` as a classic script) runs
  **synchronously in `<head>`** to set `data-theme` from `localStorage` (or
  the OS `prefers-color-scheme`) **before first paint**, so there's no flash.
  `theme.toggle()` in `web/app/theme.ts` flips it; the header toggle calls it.
- Every surface follows the toggle. Canvas charts cannot use `var()`, so
  they read the tokens when they draw and draw again on `va-theme-change`.

## Component classes

Component stylesheets are imported from `web/ui-src/input.css` and usually
live in the `components` cascade layer. The `base` layer defines element
defaults. The `utilities` layer contains app-level overrides, including the
rules for hidden content and screen-reader-only labels. Put component-specific
spacing, layout and typography on the component's selectors.

## Fonts (self-hosted)

Redesigned surfaces use the variable font **Atkinson Hyperlegible Next**
through `--va-font-sans`. **Archivo** remains the default for legacy content.
The faces in `web/ui-src/fonts.css` and `web/ui-src/font-sans.css` use
`font-display: optional`, and `index.html` preloads the above-the-fold fonts
to avoid text reflow. `make fonts` copies the committed WOFF2 files from
`node_modules`. Vite fingerprints the Archivo fonts. The app and guide share
Atkinson Hyperlegible Next at its stable path under `/fonts/`.

## Build

`make web-build` bundles the stylesheets and TypeScript with Vite. Both
the installed app and the browser release load the resulting fingerprinted
stylesheet. `make web-dev` serves live CSS updates, and `make web-install`
installs the front-end tools and fonts.

A server started from a source checkout refuses a build made before a change to
any file in `web/ui-src/`. The error names `make web-build`.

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

Timeline and Compare call `refreshPalette()` to resolve canvas colors through
`getComputedStyle`, then repaint on the `va-theme-change` event from
`web/app/theme.ts`. The vowel panels and trend chart use SVG, which can read
`var()` directly.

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
