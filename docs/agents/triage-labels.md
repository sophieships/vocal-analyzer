# Triage labels

The engineering skills speak in five canonical triage roles. This table maps each role to the label this repo uses.

| Role in mattpocock/skills | Label in this repo | Meaning |
| --- | --- | --- |
| `needs-triage` | no label | A new issue nobody has read yet |
| `needs-info` | `needs-decision` | Waiting on the maintainer for an answer or a decision |
| `ready-for-agent` | `ready-for-agent` | Fully specified, with an acceptance check in the body, ready for an unattended agent |
| `ready-for-human` | `needs-decision` | The maintainer does it or decides who does |
| `wontfix` | `wontfix` | Will not be actioned |

When a skill names a role, apply the label from the second column. `needs-decision` is the one label for anything blocked on the maintainer, whichever role the skill meant.

## Confidence labels

An issue can carry one confidence label beside its triage label. It says how sure the filer is that the work is worth doing as written.

| Label | Meaning |
| --- | --- |
| `confidence:high` | Strong evidence for benefit and a bounded implementation approach |
| `confidence:medium` | Useful work with unresolved design, product or validation choices |
| `confidence:low` | Investigation only; value of the proposed abstraction is unproven |
