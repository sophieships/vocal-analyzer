"""Load the private service environment for launchd, then exec the server."""

import json
import os
import sys
from pathlib import Path


def main() -> None:
    env_file, binary, *arguments = sys.argv[1:]
    assignment = Path(env_file).read_text().strip()
    name, value = assignment.split("=", 1)
    if name != "VOCAL_WEB_SECRET":
        raise ValueError("Unexpected service environment variable")
    os.environ[name] = json.loads(value)
    os.execv(binary, [binary, *arguments])


if __name__ == "__main__":
    main()
