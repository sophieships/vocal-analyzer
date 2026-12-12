# Vocal Analyzer — design system

Foundational design specification for the redesigned web UI. The app defines all design tokens as CSS custom properties in `src/vocal_analyzer/web/static/tokens.css`.

The specification is split into four files by section so each stays under the repository's 20,000-byte file cap. Section numbers remain stable across files:

| Sections | File |
| --- | --- |
| §1 Rationale · §2 Color · §3 Typography | [Design foundations](DESIGN-FOUNDATIONS.md) |
| §4 The band-scale · §5 Core components | [Core components](DESIGN-COMPONENTS.md) |
| §6 App shell | [App shell](DESIGN-SHELL.md) |
| §7 Voice and copy | [Voice and copy](DESIGN-VOICE.md) |

When the final redesigned surface ships, these rules fold into [`docs/design/design-system.md`](../design-system.md) and [`README.md`](README.md) is retired.
