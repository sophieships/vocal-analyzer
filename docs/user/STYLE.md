# User docs style guide

Rules for the user guide in `docs/user/en/*.md`. Developer material belongs in
`docs/ARCHITECTURE.md` or `docs/design/`.

## Content

1. **One reader per page.** Learner pages contain no repo paths, Python names, API routes,
   `make` or `uv` commands, reason codes or algorithm names the reader doesn't need.
   Installed-app pages (`versions: installed`) may give commands. Reason codes appear only
   in Troubleshooting's "If you report a bug" section.
2. **State each fact once.** Each limit has one home page; elsewhere, one sentence and a
   link to it. The general framing (bands are references, not verdicts) lives on
   *What the numbers can and can't tell you*.
3. **Use the app's words.** Name every cell, button and message in bold, exactly as the app
   renders it. Check the string in the code before quoting it.
4. **Don't repeat the screen.** Skip label lists, status strings, colors and button tours.
   Explain what a number means, why it changed and what to do next.
5. **Methods in one plain sentence**, such as "Searches several formant ceilings and keeps
   the steadiest tracks." The exact procedure goes in `docs/design/`.
6. **Edit in place.** When behavior changes, rewrite the sentence that describes it. Record
   the change on *What's new*, not in a paragraph added to the page. A What's new entry is one
   or two sentences, and only for a change a learner would notice: something new they can do,
   a number that now reads differently, something removed or a limit that moved. Fixes,
   layout changes, wording changes and CLI or JSON changes get no entry; CLI and JSON changes
   go to `CHANGELOG.md`.
7. **Cite only checked sources**, inline as `([Author Year](/docs/sources#anchor))`. Every
   work is listed once, on *Sources*; pages have no reference lists.
8. **Metric pages** have **In brief** (three bullets: what it measures, what moves it, what
   it can't tell you), **What you see** (cells by on-screen label), **Reference bands**
   (only where the app draws them) and **When it's unreliable**.

## Voice

- Descriptive about measurements: say what a number measures and how it relates to
  perception, not what the reader should do about it. Suggestions are allowed for
  practice: how to record, which exercise to try, what to do about a message.
- Plain, literal sentences. No metaphor, flourish, "simply" or marketing.
- American spelling. Journal names and paper titles in Sources stay as published.
- One name per thing, the names in `docs/design/redesign/DESIGN-VOICE.md` §7: the analyzer,
  your band, Tracking only, Recordings, recording and take, reading, session and stage.
- Dates as the app prints them, month first: "Oct 9".
- No serial comma: "pitch, resonance and expressiveness".
- State a reassurance or a limit once per page.
- Keep paragraphs short and scannable; shorter is better.

## Mechanics

- Pages live flat in `docs/user/en/`, named `<slug>.md`, with front matter `title`, `slug`,
  `category` (`getting-started`, `how-to`, `explanation` or `reference`) and optionally
  `versions: installed`. The browser build leaves installed pages out and fails if a
  browser page links to one.
- Each page has one `# H1` matching its title. `##`–`####` headings get ids from their text
  (`## Median F0` → `#median-f0`); renaming a heading changes its id.
- Link by slug: `[Pitch](/docs/pitch#median-f0)`. The docs tests fail on any `/docs/` link
  in pages, `docs_registry.py`, the catalog or the app that doesn't resolve to a page and
  heading.
- Adding or removing a page updates `_nav.yml` and, for metric pages,
  `src/vocal_analyzer/web/docs_registry.py` and the regenerated catalog, in the same commit.
- Band values are template variables (`{{ pitch_feminine_low }}` and so on) filled from
  `models/ranges.py` by `scripts/build_docs.py`. Never type a band number.
- The glossary's metric entries are template variables (`{{ tooltip_f0 }}` and so on) filled
  from `summaries/tooltips.py`, the same text as the app's **?** button. Correct a metric
  explanation there, not in the page.
- Edit the Markdown and run `make docs`; `src/vocal_analyzer/web/docs/` is generated.
