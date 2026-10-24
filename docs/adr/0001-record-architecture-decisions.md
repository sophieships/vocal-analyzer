# 0001. Record architecture decisions as MADRs under `docs/adr/`

Status: accepted, 2026-10-24 (proposed 2026-10-23; revised after crosscheck rounds 1 and 2). Deciders: Sophie. Scenarios: S5, S6.

## Context

`AGENTS.md` tells agents to read `docs/adr/` before exploring; the directory does not exist on main
`3218a0d9`. Decisions live in `docs/design/*.md` (seven documents), `GLOSSARY.md`, issue threads and the
`<agent notes>` folders. Lane 09's cold-agent benchmark scored 19/20 but spent 183 turns per round of ten
questions (3 runs, range 168–208). Its slowest question, Q10 (38, 40 and 74 turns), asks which files and
registration points a new metric family touches; that is an inventory question the `metric-change` skill
and ADR 0008's table-driven registry answer, not one an ADR answers. The questions that an ADR does
answer are the "why" questions (Q3 evidence tiers, Q6 delete safety, Q9 benchmark gating), which took
13–30 turns each.

## Decision

Each architecture decision is one file `docs/adr/NNNN-<slug>.md` in the MADR shape used here: status,
context, decision, alternatives, scenario scoring against `<agent notes>`, sensitivity and tradeoff
points, risks, non-risks, assumptions, a falsifiable prediction, a revisit trigger, and evidence as
`file:line`. A superseded ADR keeps its number and gets `Status: superseded by NNNN`. The utility tree is
copied to `docs/adr/0000-utility-tree.md` so the scoring rows resolve inside the repo. `docs/design/*.md`
stay as they are: they describe mechanisms; ADRs record choices between mechanisms.

## Alternatives considered

- Keep decisions in `docs/design/` prose. Rejected: a design document describes the current mechanism, so a
  reader cannot tell a choice from a description, and a change rewrites the record.
- Decisions in issue threads only. Rejected: lane 09 Q10 shows the cost of reconstructing a rationale from
  threads.

## Scenario scoring

| S1 | S2 | S3 | S4 | S5 | S6 | S7 | S8 | S9 | S10 | S11 | S12 | S13 | S14 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 0 | 0 | 0 | + | + | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |

## Sensitivity and tradeoff points

Sensitivity: S5 depends on the ADRs being found, which depends on `AGENTS.md` naming the directory (it
already does). Tradeoff: writing cost per decision against reconstruction cost; the prediction below bounds
the reconstruction side.

## Risks and non-risks

Risk: ADRs rot when a decision is reversed in a PR without a superseding file. Mitigation: the PR template
line "ADR touched: none / NNNN" (a plain line, like the size line in repo-gates).
Non-risk: volume. Nine ADRs cover the current set; the repo closed 205 issues in September and 223 in October 2026 (lane 17
`<agent notes>`), but decisions at this level arrive a few times a quarter.

## Assumptions

Agents read `docs/adr/` because `AGENTS.md` says so; lane 09's harness can be rerun unchanged.

## Falsifiable prediction

Rerunning lane 09 after `docs/adr/` exists with these nine files, three rounds, same model and effort as
the 2026-10-22 runs (Opus 5.5, medium, read-only tools, no memory), with `<agent notes>`'s revision guard
parameterised to the new commit and the answer key held out of the cold context as the harness already
does: the median total turns over the three rounds is below 168 (the best 2026-10-22 round) with the
score at 19/20 or better; and none of the ten answers cites a `docs/design` file for a choice an ADR
records. Pass is below 168; fail is at or above 183 (the 2026-10-22 mean); between them the result is
inconclusive and a fourth and fifth round are run. The grader is a Claude agent applying `<agent notes>`
as in the 2026-10-22 runs, not the author of the ADRs. Contamination: the ADRs were written by an agent
that had read the answer key; they contain no question text or key text (checked by grepping the key's
"Amendments" phrases against `<agent notes>`).

## Revisit trigger

A rerun of lane 09 at or above 183 median turns, or a quarter in which no ADR is written while
`docs/design/` gains a decision.

## Evidence

`AGENTS.md:44`; lane 09 `<agent notes>` (Q10), `<agent notes>` (revision guard),
`<agent notes>` (per-question turns);
`/bin/ls docs/adr` on main fails; `<agent notes>` A6.
