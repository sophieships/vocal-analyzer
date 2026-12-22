# Documentation

Setup and verification instructions live in [`../README.md`](../README.md) and [`../CONTRIBUTING.md`](../CONTRIBUTING.md). Agent operating rules live in [`../AGENTS.md`](../AGENTS.md). Where documentation and source code disagree, the source code is authoritative and the documentation must be updated.

## What belongs in documentation

Keep documentation for facts that code, OpenAPI schemas, type definitions, and tests cannot express on their own: acoustic definitions, published references, architectural boundaries, UI specifications, operational runbooks, and learner guides.

| Kind of fact | Home | Holds | Does not hold |
| --- | --- | --- | --- |
| Domain vocabulary | [`../GLOSSARY.md`](../GLOSSARY.md) | Acoustic, validation, practice, and UI terms, synonyms to avoid, and comparison-identity rules | Implementation details or step-by-step procedures |
| System overview | [`ARCHITECTURE.md`](ARCHITECTURE.md) | Runtime boundaries, packages, data flow, invariants, and change-impact map | Per-endpoint route lists or historical migration logs |
| Architectural trade-offs | [`adr/`](adr/README.md) | Non-obvious, costly-to-reverse decisions, rejected alternatives, and revisit triggers | Completed refactor checklists, private folder paths, or obvious structural facts |
| Engineering & scientific specs | [`design/`](design/) & [`science/`](science/) | Estimator math, method versioning, tolerances, job/API contracts, and published citations | Dated amendment chains or private evidence paths |
| UI specification | [`design/redesign/`](design/redesign/README.md) | Surface-by-surface layout, interaction, and state contracts | On-screen sentences (the code holds the wording), session critique diaries, Figma node IDs, or shipped CSS class names |
| HTTP & WebSocket API | [`api/README.md`](api/README.md), [`api/realtime.md`](api/realtime.md), `api/openapi.json` | Error envelope, authentication, upload limits, and live WebSocket frame protocol | Hand-copied schema fields already in `openapi.json` |
| Validation & evidence | [`validation.md`](validation.md) | Evidence tiers, benchmark anchors, no-change repeatability, and scope boundaries | Repeated disclaimers or unreleased claims |
| Benchmarks | [`../BENCHMARKS.md`](../BENCHMARKS.md) & `../benchmarks/` | Suite definitions, commands, blessing procedure, and study reports | Raw audio or private-local manifests |
| Deployment & operations | [`deploy/`](deploy/) | Personal-server install/deploy/backup and Cloudflare Pages release/revocation runbooks | Host-specific secrets or current host state |
| User guide | [`user/en/`](user/en/) ([`user/STYLE.md`](user/STYLE.md)) | Answers to the questions learners arrive with, served at `/docs/` in both builds; CI caps its total word count | Descriptions of the screen, measurements the app does not show, repository paths, Python symbols, or developer commands (except `versions: installed` pages) |
| Agent rules | [`../AGENTS.md`](../AGENTS.md) & [`agents/`](agents/) | Gates, invariants, and GitHub tracker/triage conventions | Duplicated setup guides or private session details |

## Writing standard

Write technical documentation like a dry, well-organized acoustic and software-engineering textbook, following ASD-STE100 principles paired with standard scientific and engineering terminology. Learner pages in `docs/user/en/` follow the additional audience rules in [`user/STYLE.md`](user/STYLE.md).

- **Use standard terminology verbatim.** Use published acoustic, phonetic, and statistical terms directly with citations (for example, *fundamental frequency*, *formant dispersion*, *CPPS*, *H1\*−H2\**, *MDC95*, *interquartile range*). Do not paraphrase standard terms into informal descriptions.
- **State current facts directly.** Write in present tense. When behavior changes, rewrite the affected section in place. Do not append dated amendment chains, status stamps, session critique logs, or notes about superseded behavior; git holds the history.
- **Keep sentences and paragraphs bounded.** Put one main idea in each sentence and keep paragraphs short and scannable (use tables and lists for multi-item rules). Never cram multi-sentence specifications onto a single unwrapped line.
- **Use unambiguous obligation words in specifications.** Use `must` for requirements and `can` for permissions or possibilities, or state rules directly in present tense. Avoid `should`, `may` (lowercase), `might`, and `could` in contracts.
- **Use American spelling.** Write *analyzes*, *canceled*, *behavior*, *modeling*, *normalize*. Keep published paper titles, journal names, and external identifiers verbatim.
- **State boundaries once and omit filler.** State a scope limit or non-claim clearly once rather than repeating defensive disclaimers in every section. Exclude buzzwords (`leverage`, `robust`, `seamless`, `first-class`) and vague filler (`in terms of`, `with respect to`, `and/or`).
- **Keep public text public.** Never cite issue or pull request numbers, local machine paths, private note folders, internal session/lane IDs, or values measured from the maintainer's own recordings in tracked documentation.
