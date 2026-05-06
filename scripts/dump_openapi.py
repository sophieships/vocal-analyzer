"""Write the FastAPI OpenAPI schema to a JSON file."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from vocal_analyzer.web.app import create_app


def dump_openapi(path: Path) -> None:
    schema = create_app().openapi()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(schema, indent=2, sort_keys=True) + "\n")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "path",
        nargs="?",
        type=Path,
        default=Path("docs/api/openapi.json"),
        help="Output path for the OpenAPI JSON artifact.",
    )
    args = parser.parse_args()
    dump_openapi(args.path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
