"""Write the service env file that holds VOCAL_WEB_SECRET, readable only by its owner."""

import json
import os
import sys
from pathlib import Path

path = Path(sys.argv[1])
if "VOCAL_WEB_SECRET" in os.environ or not path.exists():
    secret = os.environ.get("VOCAL_WEB_SECRET", "")
    if any(ord(c) < 32 or ord(c) == 127 for c in secret):
        sys.exit("VOCAL_WEB_SECRET must not contain control characters")
    # An empty VOCAL_WEB_SECRET is the documented way to disable the guard, and
    # a stale empty export looks the same — say which key is being cleared.
    if not secret and path.exists() and json.loads(path.read_text().split("=", 1)[1]):
        print(
            f"VOCAL_WEB_SECRET is empty — clearing the key in {path}; "
            "the write guard will be off."
        )
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.fchmod(fd, 0o600)
    with os.fdopen(fd, "w") as stream:
        stream.write("VOCAL_WEB_SECRET=" + json.dumps(secret, ensure_ascii=False) + "\n")
else:
    path.chmod(0o600)
