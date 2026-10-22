"""Service credentials survive restarts without entering supervisor arguments."""

from __future__ import annotations

import contextlib
import importlib.util
import json
import os
import signal
import subprocess
import sys
from io import BytesIO
from pathlib import Path
from urllib.error import HTTPError

import pytest

ROOT = Path(__file__).resolve().parents[1]


def run_installer(env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    """Run the installer; a hang fails the test instead of stalling the suite.

    The installer gets its own process group, and a timeout or an interrupt
    kills the whole group: killing only bash would leave a child it forked
    blocked for good, and in its own session the installer never sees Ctrl-C.
    """
    with subprocess.Popen(
        ["bash", str(ROOT / "scripts/install_service.sh")],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    ) as process:
        try:
            stdout, stderr = process.communicate(timeout=60)
        except BaseException:
            # The group may already be gone (reaped while an interrupted
            # communicate() waited, or only zombies left); then there is
            # nothing to kill, and the original exception must stand.
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.killpg(process.pid, signal.SIGKILL)
            raise
    if process.returncode:
        raise subprocess.CalledProcessError(process.returncode, process.args, stdout, stderr)
    return subprocess.CompletedProcess(process.args, process.returncode, stdout, stderr)


@pytest.mark.parametrize("platform", ["Darwin", "Linux"])
def test_installer_persists_private_environment(tmp_path: Path, platform: str) -> None:
    home = tmp_path / "home"
    home.mkdir()
    repo = tmp_path / "repo"
    bins = repo / ".venv/bin"
    bins.mkdir(parents=True)
    interpreter = bins / "python"
    interpreter.write_text(f'#!/bin/sh\nexec "{sys.executable}" "$@"\n')
    interpreter.chmod(0o755)
    binary = bins / "vocal-analyzer"
    binary.write_text("#!/bin/sh\nexit 0\n")
    binary.chmod(0o755)
    (repo / "scripts").mkdir()
    (repo / "scripts/write_service_env.py").symlink_to(ROOT / "scripts/write_service_env.py")
    mocks = tmp_path / "bin"
    mocks.mkdir()
    commands = {
        "uname": f"echo {platform}",
        "git": f'echo "{repo}"',
        "launchctl": '[ "$1" != print ]',
        "systemctl": "exit 0",
        "lsof": "exit 1",
        "curl": "exit 0",
    }
    for name, body in commands.items():
        path = mocks / name
        path.write_text("#!/bin/sh\n" + body + "\n")
        path.chmod(0o755)
    secret = 'secret $dollar `literal` \\"quoted'
    env = {
        "HOME": str(home),
        "USER": "test-user",
        "PATH": f"{mocks}:{os.environ['PATH']}",
        "VOCAL_WEB_SECRET": secret,
    }
    result = run_installer(env)
    env_file = home / ".config/vocal-analyzer/service.env"
    assert env_file.stat().st_mode & 0o777 == 0o600
    assert json.loads(env_file.read_text().split("=", 1)[1]) == secret
    config = home / (
        "Library/LaunchAgents/com.vocal-analyzer.serve.plist"
        if platform == "Darwin"
        else ".config/systemd/user/vocal-analyzer.service"
    )
    if platform == "Linux":
        # systemd reads the value verbatim: a quoted path is not absolute and
        # the unit would start with no secret at all.
        assert f"EnvironmentFile={env_file}\n" in config.read_text()
    else:
        assert str(env_file) in config.read_text()
    assert secret not in config.read_text() + result.stdout + result.stderr
    if platform == "Darwin":
        runner = ROOT / "scripts/run_service.py"
        capture = repo / "capture.py"
        capture.write_text("import os; print(os.environ['VOCAL_WEB_SECRET'])")
        restarted = subprocess.run(
            [sys.executable, str(runner), str(env_file), sys.executable, str(capture)],
            env={k: v for k, v in env.items() if k != "VOCAL_WEB_SECRET"},
            capture_output=True,
            text=True,
            check=True,
        )
        assert restarted.stdout.rstrip("\n") == secret
    # Reinstall without a supplied replacement preserves the credential.
    env.pop("VOCAL_WEB_SECRET")
    run_installer(env)
    assert json.loads(env_file.read_text().split("=", 1)[1]) == secret
    # An empty value disables the guard (the documented opt-out) and names the
    # key it cleared, so a stale empty export is not a silent downgrade.
    env["VOCAL_WEB_SECRET"] = ""
    cleared = run_installer(env)
    assert "VOCAL_WEB_SECRET is empty" in cleared.stdout
    assert json.loads(env_file.read_text().split("=", 1)[1]) == ""


def test_compose_forwards_secret() -> None:
    import yaml

    service = yaml.safe_load((ROOT / "compose.yml").read_text())["services"]["vocal-analyzer"]
    assert "VOCAL_WEB_SECRET=${VOCAL_WEB_SECRET:-}" in service["environment"]


@pytest.mark.parametrize("guard_enabled", [False, True])
def test_verify_requires_rejection_and_authenticated_success(
    monkeypatch: pytest.MonkeyPatch,
    guard_enabled: bool,
) -> None:
    spec = importlib.util.spec_from_file_location(
        "verify_service", ROOT / "scripts/verify_service.py"
    )
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    calls = []

    def request(req: object, timeout: int) -> BytesIO:
        calls.append(req)
        if guard_enabled and not req.has_header("X-vocal-auth"):
            raise HTTPError(
                req.full_url, 401, "Unauthorized", {}, BytesIO(b'{"code":"auth_required"}')
            )
        response = BytesIO(b'{"ok":true}')
        response.status = 200
        return response

    monkeypatch.setattr(module, "urlopen", request)
    if guard_enabled:
        module.verify("http://localhost:8642", "secret")
        assert len(calls) == 2
    else:
        with pytest.raises(ValueError, match="guard is not enforced"):
            module.verify("http://localhost:8642", "secret")
