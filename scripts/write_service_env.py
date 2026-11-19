"""Write the service env file, readable only by its owner.

It holds VOCAL_WEB_SECRET and VOCAL_ALLOWED_HOSTS, one ``NAME="json string"`` line each,
a form both systemd's EnvironmentFile= and ``read_service_env`` read. A variable set in the
installer's environment replaces the saved value; one left unset keeps it.
"""

import json
import os
import sys
from pathlib import Path

SERVICE_ENV_NAMES = ("VOCAL_WEB_SECRET", "VOCAL_ALLOWED_HOSTS")


def read_service_env(path: Path) -> dict[str, str]:
    """Return the variables saved in ``path``, or none when it does not exist."""
    if not path.exists():
        return {}
    values: dict[str, str] = {}
    for line in path.read_text().splitlines():
        if not line.strip():
            continue
        name, value = line.split("=", 1)
        if name not in SERVICE_ENV_NAMES:
            raise ValueError("Unexpected service environment variable")
        values[name] = json.loads(value)
    return values


def main() -> None:
    path = Path(sys.argv[1])
    saved = read_service_env(path)
    values = {name: os.environ.get(name, saved.get(name, "")) for name in SERVICE_ENV_NAMES}
    for name, value in values.items():
        if any(ord(c) < 32 or ord(c) == 127 for c in value):
            sys.exit(f"{name} must not contain control characters")
    # An empty VOCAL_WEB_SECRET is the documented way to disable the guard, and
    # a stale empty export looks the same — say which key is being cleared.
    if not values["VOCAL_WEB_SECRET"] and saved.get("VOCAL_WEB_SECRET"):
        print(
            f"VOCAL_WEB_SECRET is empty — clearing the key in {path}; the write guard will be off."
        )
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.fchmod(fd, 0o600)
    with os.fdopen(fd, "w") as stream:
        for name, value in values.items():
            stream.write(name + "=" + json.dumps(value, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
