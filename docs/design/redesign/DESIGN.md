# Vocal Analyzer — design system (Session 0)

This file is the foundation for every later design session and for the implementation session. The component sheet that goes with it is the Design canvas "Vocal Analyzer — design system" (sixteen artboards, numbered to match the sections below). [`src/vocal_analyzer/web/static/tokens.css`](../../../src/vocal_analyzer/web/static/tokens.css) holds every value in this document as CSS custom properties; the canvas prints the 17 Oct export of that file on its last board.

Revision 1 (same day): the accent is now ink rather than iris; readings sit on the page and only actionable things are cards; the near state is defined by the analyzer's per-metric margin; Lucide is the icon set; a tokens page was added.

The document is split into three files by section, so each stays under the repository's file-size cap. Section numbers are unchanged, so a reference such as "DESIGN.md §4" names the section in the file listed below.

| Sections | File |
|---|---|
| §1 Rationale · §2 Color · §3 Typography | [DESIGN-FOUNDATIONS.md](DESIGN-FOUNDATIONS.md) |
| §4 The band-scale · §5 Core components | [DESIGN-COMPONENTS.md](DESIGN-COMPONENTS.md) |
| §6 App shell | [DESIGN-SHELL.md](DESIGN-SHELL.md) |
| §7 Voice and copy · §8 Critique of the draft · §9 Status | [DESIGN-VOICE.md](DESIGN-VOICE.md) |

When the last redesigned surface ships, these three files fold into `docs/design/design-system.md` and `docs/design/redesign/` is deleted (see [README.md](README.md)).
