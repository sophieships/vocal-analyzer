# User Docs Style Guide

This guide governs the user-facing docs site under `docs/user/en/*.md`. It
is separate from the developer-facing docs under `docs/design/` and
`docs/ARCHITECTURE.md` — those stay technical, this site stays approachable.

## Audience

Voice-training learners and curious users, not clinicians, teachers, or
developers. Assume:

- Basic English reading ability; no acoustics jargon without a definition.
- No Python or command-line background.
- Interest in "what does this number mean for my voice?", not
  "which flag to pass to which function."

## Heading levels

- Every page has exactly one `# H1`, matching the `title` frontmatter field.
- Subsections use `## H2`; deeper nesting (`### H3`, `#### H4`) is fine but
  avoid going past H4.
- Do not use bare bold lines as pseudo-headings; use a real heading so
  the sidebar / anchor machinery can find the section.

## Frontmatter

Each page must include a YAML-style frontmatter block:

```
---
title: Short, sentence case
slug: kebab-case-slug
category: one of getting-started | explanation | reference | how-to | further-reading
versions: all | installed   (optional, default all)
---
```

- `slug` drives the URL (`/docs/<slug>`) and must match the file stem.
- `category` seeds the sidebar grouping (see `_nav.yml`).
- `versions: installed` marks a page that applies only to the installed app. The browser
  build (`scripts/build_docs.py --version browser`) leaves it out of the site and the
  sidebar, and fails if a page it keeps links to it.

## Voice and tone

- Descriptive, never prescriptive. We explain what a number measures and
  how it relates to perception, not what the user "should" do with it.
- Avoid coaching language ("try to", "aim for") in reference pages. The
  goal profiles page is the single place where targets are discussed.
- Use second person sparingly and only when it is clearly more natural
  than a generic phrasing.

## Citation format

Cite inline as `(Author YEAR)` or `(Author1 & Author2 YEAR)`. Each page
that cites anything ends with a level-2 `## References` section listing
the full references in plain text. Links to DOIs or publisher pages are
encouraged but not required.

## Metric-bands tables

Reference pages for classified metrics (pitch, resonance) render band
values from Python so the docs can never drift from the runtime. Use this
table shape:

```
| Band        | Low    | High   |
|-------------|--------|--------|
| Masculine   | {{ masculine_low }} | {{ masculine_high }} |
| Androgynous | {{ androgynous_low }} | {{ androgynous_high }} |
| Feminine    | {{ feminine_low }} | {{ feminine_high }} |
```

The template engine (commit 4) substitutes the bracketed values from
`models/ranges.py`. Never inline the raw numbers by hand.

## Callouts

Use blockquote callouts for notes, caveats, and warnings:

```
> **Note:** Extra context that is useful but not critical.

> **Caveat:** A limitation or assumption the reader must know.

> **Warning:** Something the reader might do that would give misleading
> results.
```

These render with the blockquote tint defined in the docs layout.

## File naming and IA

Files live flat under `docs/user/en/`. No subdirectories inside the
content tree — the sidebar structure is driven entirely by `_nav.yml`,
not filesystem layout. This keeps i18n ports simple: `docs/user/<lang>/`
mirrors the English tree exactly.

File names use kebab case and match the slug (`first-analysis.md`
serves at `/docs/first-analysis`).

Edit Markdown sources under `docs/user/en/` and rebuild with `make docs`.
`src/vocal_analyzer/web/docs/` is generated output and should not be edited directly.

## Internal links

Link to other pages by slug: `[pitch reference](/docs/pitch)`. Every `##`, `###`
and `####` heading gets an id made from its text: lowercased, punctuation removed,
spaces turned into hyphens. `(/docs/pitch#algorithm)` lands on the `## Algorithm`
heading, and `### Pitch dynamism quotient (PDQ)` becomes
`#pitch-dynamism-quotient-pdq`. A second heading with the same text on one page gets
`-2`, a third `-3`. Renaming a heading changes its id; the docs link test
(`tests/test_web/test_docs_content.py`) fails for any link it breaks, including links
in `docs_registry.py` and the app.

Do not link to the on-disk Markdown paths — readers only see the rendered
site, and those links would break under the `/docs/<slug>` URL shape.

## Length and density

Reference pages are skimmable, not read linearly. Aim for:

- A one-paragraph lead that states what the metric measures and why it
  matters for perception.
- A table of the reference bands when applicable.
- A short "Algorithm" section that links into deeper developer docs for
  people who want the exact implementation.
- A short "Caveats" section listing measurement conditions that degrade
  the metric.

Tutorial pages (getting started, first analysis) can run longer — they
are read end to end.

Wheel builds (including the Docker image) render this tree automatically through
the Hatch build hook. Runtime docs are read as package resources. Run `make docs`
after editing Markdown in an existing development environment.
