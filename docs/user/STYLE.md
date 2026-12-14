# User guide style

Rules for `docs/user/en/*.md`, the guide the app serves at `/docs/`.

## What goes in

1. **A page answers the questions a learner arrives with.** Add a sentence only when a
   learner who lacked it would do the wrong thing, lose data or misread a number.
2. **The guide has a fixed size.** `docs.user_guide_words` in `.repo-gates.toml` counts its
   words, and CI fails when the count rises. To add a sentence, remove one.
3. **Don't describe the screen.** If a control or message needs explaining, fix its wording
   in the app.
4. **State each fact on one page.** Link to it where a reader needs it to act.
5. **A feature doesn't earn a page or an entry by shipping.** *What's new* holds at most 12
   one-sentence entries for changes that alter how someone uses the app or reads a number.
   Delete the oldest when you add one. Other changes go to `CHANGELOG.md`.
6. **Explain only measurements the app shows.** Methods go in `docs/design/`.
7. **Cite a study only for a finding a learner would doubt**, as
   `([Leung 2018](/docs/sources#leung-2018))`. *Sources* lists the cited works and no others.

## Voice

- Plain, literal sentences with one idea each. American spelling, no serial comma.
- Say what a number measures. Don't say what the reader's voice should be.
- Bold a name only when the app shows exactly that name.
- Use the names in `docs/design/redesign/DESIGN-VOICE.md` §7.

## Mechanics

- Pages are `docs/user/en/<slug>.md` with front matter `title`, `slug`, `category`
  (`getting-started`, `how-to`, `explanation` or `reference`) and, for pages only the
  installed app has, `versions: installed`. The browser build leaves those out and fails if
  another page links to one.
- Each page has one `# H1` equal to its title. `##`–`####` headings get ids from their text,
  so renaming a heading breaks links to it; the docs tests report every broken link.
- Band numbers are template variables such as `{{ pitch_feminine_low }}`, filled from
  `models/ranges.py` by `scripts/build_docs.py`.
- Adding or removing a page updates `_nav.yml`. Every measurement the app explains has a
  heading listed in `src/vocal_analyzer/web/docs_registry.py`.
- Run `make docs` to build. `src/vocal_analyzer/web/docs/` is generated.
