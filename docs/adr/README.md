# Architecture decision records

An architecture decision record (ADR) here records one choice between mechanisms, with the reasons
for it; the documents in `docs/design/` describe the mechanisms themselves. Each record is one file
`NNNN-<slug>.md` in the MADR shape: status, context, decision, alternatives considered, scenario
scoring against the quality-attribute scenarios S1–S14 of the utility tree
([`0000-utility-tree.md`](0000-utility-tree.md)), sensitivity
and tradeoff points, risks and non-risks, assumptions, a falsifiable prediction, a revisit trigger,
and evidence as `file:line`. A new ADR takes the next unused number. A decision that replaces an
earlier one is a new ADR; the earlier file keeps its number and its status becomes
`superseded by NNNN`.

Evidence paths that begin with a dated folder name, such as
`2026-10-23-architecture-design/data-model.md`, name files in the owner's local evidence
folder, which is not in the repository.

| ADR | Title | Status | Scenarios |
|---|---|---|---|
| [0000](0000-utility-tree.md) | Utility tree: quality-attribute scenarios S1–S14, the scale every scoring row uses | reference | S1–S14 |
| [0001](0001-record-architecture-decisions.md) | Record architecture decisions as MADRs under `docs/adr/` | accepted | S5, S6 |
| [0002](0002-target-layering.md) | Target layering: shells over services over the engine over the models, in both languages | accepted | S5, S6, S11, S4, S7 |
| [0003](0003-durable-formats-and-migrations.md) | Durable formats have one owner, an explicit version, numbered migrations and real-data fixtures | accepted | S1, S3, S7, S8, S12 |
| [0004](0004-provenance-stamp.md) | Every stored report carries an explicit provenance block, written by the services layer, read by both runtimes | accepted | S1, S2, S4 |
| [0005](0005-python-owns-acoustic-rules.md) | Python owns every acoustic rule; TypeScript receives generated constants and parity fixtures | accepted | S4, S6, S1 |
| [0006](0006-fitness-functions-in-ci.md) | Layering and ratchet contracts run in CI through repo-gates | accepted | S6, S11, S5 |
| [0007](0007-runtime-parity.md) | The installed app and the browser version share one analysis entry, one presentation and one parity gate | accepted; point 4 superseded by 0010 | S4, S1, S2 |
| [0008](0008-hotspot-decomposition.md) | Decompose the four hotspots in a fixed order, each behind an existing gate | accepted | S6, S11, S5, S9 |
| [0009](0009-benchmarks-outside-the-product.md) | The benchmark harness enters the product through one adapter and never imports the shells | accepted | S11, S5, S1 |
| [0010](0010-saved-reports-use-current-bands.md) | A saved report is presented under the current goal profile and bands, like every other surface | accepted | S4, S2, S1 |
| [0011](0011-explicit-lifecycles.md) | Lifecycles are explicit state machines: one state value, a pure `step`, effects owned by their state, compare-and-set durable transitions, boot reconcilers | accepted | S3, S12, S6, S11, S5 |
| [0012](0012-rust-estimator-core.md) | The live estimators move to one Rust core that both hosts call; Python stays the reference until the hosts switch | accepted. Exercise-list amendment proposed | S4, S9, S1, S11, S6, S5 |
| [0013](0013-one-method-version-per-estimator.md) | A method version names the estimator and its settings, never the branch one recording took through it | accepted | S1, S2, S4, S5, S6 |
