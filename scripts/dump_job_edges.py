"""Write the job status diagram in docs/design/job-lifecycle.md from the edge table.

The diagram comes from ``INITIAL`` and ``EDGES`` in ``vocal_analyzer.storage.job_rows`` and
goes between the ``job-edges`` marker comments. ``--check`` writes nothing and exits 1 when
the committed diagram differs from what this script would write.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import get_args

from vocal_analyzer.storage.job_rows import EDGES, INITIAL, JobStatus

DOC = Path(__file__).resolve().parent.parent / "docs/design/job-lifecycle.md"
BLOCK = re.compile(r"(<!-- job-edges:begin -->\n).*?(<!-- job-edges:end -->)", re.DOTALL)


def render() -> str:
    order = {status: index for index, status in enumerate(get_args(JobStatus))}
    lines = ["```mermaid", "stateDiagram-v2"]
    lines += [f"    [*] --> {status}" for status in sorted(INITIAL, key=order.__getitem__)]
    edges = sorted(EDGES, key=lambda edge: (order[edge[0]], order[edge[1]]))
    lines += [f"    {source} --> {target}" for source, target in edges]
    return "\n".join([*lines, "```"]) + "\n"


def main(argv: list[str]) -> int:
    current = DOC.read_text()
    if not BLOCK.search(current):
        print(f"{DOC.name} has no job-edges markers.", file=sys.stderr)
        return 1
    contents = BLOCK.sub(lambda match: match[1] + render() + match[2], current)
    if "--check" in argv:
        if current != contents:
            print(
                f"The diagram in {DOC.name} is stale; "
                "run `uv run python scripts/dump_job_edges.py`.",
                file=sys.stderr,
            )
            return 1
        return 0
    DOC.write_text(contents)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
