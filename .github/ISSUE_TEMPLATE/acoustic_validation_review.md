---
name: Acoustic validation review
about: Track external or internal review of the acoustic validation packet
title: "Acoustic validation review: "
labels: ""
assignees: ""
---

## Packet

- Packet path: `docs/review/acoustic-validation-packet.md`
- Reviewer:
- Review date:

## Commands or artifacts inspected

- [ ] `make bench-gold`
- [ ] `make bench-smoke`
- [ ] `validation-report.md`
- [ ] `benchmarks/validation/CORPUS_SOURCING.md`
- [ ] `benchmarks/CORPUS_LICENSES.md`
- [ ] `benchmarks/tolerances.py`

## Findings

List actionable findings with file/line references where possible.

## Boundary check

- [ ] No perceptual/listener-outcome validation claim.
- [ ] No gender-classification claim.
- [ ] No clinical screening, diagnosis, or treatment claim.
- [ ] No speaker-verification claim.
- [ ] No broad accent, dialect, device, or population robustness claim.

## Follow-up

- [ ] Docs wording changes needed.
- [ ] Benchmark/reporting changes needed.
- [ ] Corpus/license follow-up needed.
- [ ] No action required.
