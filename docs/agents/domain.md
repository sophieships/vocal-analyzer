# Domain documentation

How coding agents use this repository's domain vocabulary and architectural decisions before exploring or proposing changes.

## Read before exploring

1. **[`GLOSSARY.md`](../../GLOSSARY.md)** — canonical acoustic, validation, practice, and UI terms plus synonyms to avoid.
2. **[`docs/adr/`](../adr/README.md)** — active Architecture Decision Records governing layering, durable formats, provenance, runtime parity, explicit lifecycles, Rust live estimators, and method versioning. Read every ADR touching the area you plan to change.
3. **[`docs/ARCHITECTURE.md`](../ARCHITECTURE.md)** and the relevant specification under **[`docs/design/`](../design/)** or **[`docs/validation.md`](../validation.md)** when touching analysis, storage, realtime, or UI surfaces.

## Vocabulary discipline

Use the terms defined in `GLOSSARY.md` consistently in code identifiers, issue titles, UI copy, tests, and documentation. Do not introduce synonyms listed under _Avoid_ (for example, use *your band* rather than *target band*, *Recordings* rather than *Studio* in copy, and *apparent tract length* rather than a 0–100 resonance score).

If a recurring concept is missing from `GLOSSARY.md`, add a concise textbook definition in the same pull request rather than inventing ad-hoc wording.

## Surfacing ADR conflicts

Never silently override an accepted ADR. If a proposed change conflicts with an existing ADR, flag the conflict explicitly with the specific reason to reopen it:

> _Conflicts with ADR 0010 (saved reports use current bands); reopening because…_
