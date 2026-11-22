"""Load the private service environment for launchd, then exec the server."""

import os
import sys
from pathlib import Path

from write_service_env import read_service_env


def main() -> None:
    env_file, binary, *arguments = sys.argv[1:]
    os.environ.update(read_service_env(Path(env_file)))
    os.execv(binary, [binary, *arguments])


if __name__ == "__main__":
    main()
