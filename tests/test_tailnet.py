"""Tailnet publishing requires a healthy server with its access-key guard enabled."""

import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize(
    ("health", "status", "publishes"),
    [
        ('{"status":"ok","shared_secret_enabled":true}', "0", True),
        ('{"status":"ok","shared_secret_enabled":false}', "0", False),
        ("", "22", False),
    ],
)
def test_tailnet_publishes_only_after_the_running_server_reports_its_guard(
    tmp_path: Path, health: str, status: str, publishes: bool
) -> None:
    commands = {
        "tailscale": """
case "$1 ${2:-}" in
    'status ') ;;
    'status --json') printf '%s\\n' '{"Self":{"DNSName":"node.example."}}' ;;
    'serve --bg') printf '%s\\n' "$*" > "$TEST_SERVE_LOG" ;;
    *) exit 1 ;;
esac
""",
        "curl": """
case "$*" in
    *'Host: node.example http://127.0.0.1:8642/api/v1/health') ;;
    *) exit 1 ;;
esac
printf '%s\\n' "$TEST_HEALTH"
exit "$TEST_CURL_STATUS"
""",
    }
    for name, script in commands.items():
        path = tmp_path / name
        path.write_text("#!/bin/sh\n" + script)
        path.chmod(0o755)
    log = tmp_path / "serve.log"
    result = subprocess.run(
        ["bash", str(ROOT / "scripts/tailnet.sh"), "on"],
        env={
            **os.environ,
            "PATH": f"{tmp_path}:{os.environ['PATH']}",
            "VOCAL_PORT": "8642",
            "TEST_HEALTH": health,
            "TEST_CURL_STATUS": status,
            "TEST_SERVE_LOG": str(log),
        },
        capture_output=True,
        text=True,
        timeout=5,
        check=False,
    )
    if publishes:
        assert result.returncode == 0, result.stderr
        assert log.read_text() == "serve --bg --https=443 http://127.0.0.1:8642\n"
    else:
        assert result.returncode == 1
        assert "configured access key" in result.stderr
        assert not log.exists()
