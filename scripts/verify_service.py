"""Verify both rejection and acceptance of the service's authenticated no-op."""

import json
import os
import sys
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from write_service_env import read_service_env


def verify(base_url: str, secret: str) -> None:
    for authenticated in (False, True):
        headers = {"X-Vocal-Auth": secret} if authenticated else {}
        request = Request(base_url + "/api/v1/auth/check", headers=headers, method="POST")
        try:
            with urlopen(request, timeout=5) as response:
                status, body = response.status, json.load(response)
        except HTTPError as error:
            status, body = error.code, json.load(error)
        if authenticated:
            if status != 200 or body != {"ok": True}:
                raise ValueError("Authenticated write was rejected")
        elif (status, body.get("code")) not in ((401, "auth_required"), (403, "auth_invalid")):
            raise ValueError("Unauthenticated write was accepted: guard is not enforced")


def main() -> None:
    secret = os.environ.get("VOCAL_WEB_SECRET")
    env_file = Path.home() / ".config/vocal-analyzer/service.env"
    if secret is None:
        secret = read_service_env(env_file).get("VOCAL_WEB_SECRET")
    if not secret or not secret.strip():
        sys.exit("No service access key configured")
    port = os.environ.get("VOCAL_PORT", "8642")
    try:
        verify(f"http://127.0.0.1:{port}", secret.strip())
    except (ValueError, URLError):
        sys.exit("Service verification failed: check service health and access-key configuration")
    print("Service verified: unauthenticated writes rejected; authenticated writes accepted.")


if __name__ == "__main__":
    main()
