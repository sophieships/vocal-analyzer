"""Packaging regression tests."""

from __future__ import annotations

import subprocess
from pathlib import Path
from zipfile import ZipFile

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_wheel_serves_benchmark_artifacts(tmp_path: Path) -> None:
    """The installed app reads public baseline bundles from its own package."""
    dist_dir = tmp_path / "dist"
    result = subprocess.run(
        ["uv", "build", "--out-dir", str(dist_dir)],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, f"uv build failed:\n{result.stderr}"

    wheels = sorted(dist_dir.glob("vocal_analyzer-*.whl"))
    assert len(wheels) == 1, f"expected exactly one wheel, found: {wheels}"

    with ZipFile(wheels[0]) as wheel:
        names = set(wheel.namelist())

    git_offenders = [n for n in names if n.endswith(("/.gitignore", "/.gitkeep"))]
    assert not git_offenders, f"git placeholder files leaked into wheel: {git_offenders}"

    assert "vocal_analyzer/web/docs/en/index.html" in names
    # No index has the Rust binding the package depends on; install its wheel beside it,
    # as the Docker image does.
    core_dir = tmp_path / "core-dist"
    subprocess.run(
        ["uv", "build", "--wheel", "--out-dir", str(core_dir), "rust/crates/vocal-core-py"],
        check=True,
        cwd=REPO_ROOT,
    )
    (core_wheel,) = core_dir.glob("vocal_analyzer_core-*.whl")
    _check_installed_wheel(wheels[0], core_wheel, tmp_path)
    _check_base_install(wheels[0], core_wheel, tmp_path)


def _installed(outside: Path, *install: str) -> tuple[Path, dict[str, str]]:
    """A new environment in ``outside`` after ``uv pip install`` with the arguments
    ``install``: its ``bin`` directory, and an environment that keeps the app's files inside
    ``outside``."""
    import os

    venv = outside / "venv"
    subprocess.run(["uv", "venv", str(venv)], check=True, cwd=outside)
    subprocess.run(
        ["uv", "pip", "install", "--python", str(venv / "bin" / "python"), *install],
        check=True,
        cwd=outside,
    )
    env = {key: value for key, value in os.environ.items() if key != "PYTHONPATH"}
    for key in ("XDG_DATA_HOME", "XDG_CACHE_HOME", "XDG_CONFIG_HOME"):
        env[key] = str(outside / key)
    return venv / "bin", env


def _check_base_install(wheel: Path, core_wheel: Path, tmp_path: Path) -> None:
    """The wheel with no extra, beside the versions the lock file gives its dependencies,
    analyses a recording from the command line. A new resolution can bring in a package
    through a newer dependency that the locked versions do not."""
    import json

    base = tmp_path / "base"
    base.mkdir()
    export = ["uv", "export", "--frozen", "--no-default-groups", "--no-emit-project", "--no-hashes"]
    locked = subprocess.run(export, check=True, capture_output=True, text=True, cwd=REPO_ROOT)
    # The export names the Rust binding by its path in the checkout; its wheel stands in.
    pins = [line for line in locked.stdout.splitlines() if not line.startswith(".")]
    (base / "locked.txt").write_text("\n".join(pins) + "\n")
    bin_dir, env = _installed(
        base, "--no-deps", "-r", str(base / "locked.txt"), str(wheel), str(core_wheel)
    )
    env["VOCAL_ANALYZER_DATA_DIR"] = str(base / "data")
    env["VOCAL_ANALYZER_CONFIG_DIR"] = str(base / "config")
    fixture = REPO_ROOT / "spikes" / "fixtures" / "cmu-slt-a0001.wav"
    result = subprocess.run(
        [str(bin_dir / "vocal-analyzer"), "analyze", str(fixture), "--format", "json", "--no-save"],
        capture_output=True,
        text=True,
        cwd=base,
        env=env,
    )
    assert result.returncode == 0, result.stderr
    # The fixture is a female speaker's sentence.
    assert 170.0 < json.loads(result.stdout)["analysis"]["pitch"]["median"] < 210.0


def _check_installed_wheel(wheel: Path, core_wheel: Path, tmp_path: Path) -> None:
    import json
    import socket
    from urllib.request import urlopen

    from scripts.check_packaged_docs import check

    outside = tmp_path / "outside"
    outside.mkdir()
    bin_dir, env = _installed(outside, f"{wheel}[web]", str(core_wheel))
    python = bin_dir / "python"
    missing = subprocess.run(
        [str(python), "-c", "import benchmarks"],
        cwd=outside,
        env=env,
        capture_output=True,
        text=True,
    )
    assert missing.returncode == 1
    assert "ModuleNotFoundError: No module named 'benchmarks'" in missing.stderr

    env["VOCAL_ANALYZER_DATA_DIR"] = str(outside / "data")
    env["VOCAL_ANALYZER_CONFIG_DIR"] = str(outside / "config")
    env["VOCAL_ANALYZER_ARTIFACTS_DIR"] = str(outside / "artifacts")
    env["VOCAL_ANALYZER_HISTORY_DIR"] = str(outside / "history")
    env["VOCAL_ANALYZER_RUNS_DIR"] = str(outside / "runs")
    subprocess.run(
        [
            str(python),
            "-c",
            """
from vocal_analyzer.benchmark_reader import baselines, paths

assert not paths.IS_CHECKOUT
paths.ensure_layout()
baseline = baselines.latest_blessed_baseline("public-seed")
assert baseline
bundle = baselines.baseline_dir(baseline)
assert baselines.read_json(bundle / "metadata.json")["suite"] == "public-seed"
assert baselines.read_json(bundle / "results.json")
""",
        ],
        check=True,
        cwd=outside,
        env=env,
    )
    assert (outside / "runs").is_dir()
    assert (outside / "history").is_dir()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    server = subprocess.Popen(
        [
            str(python),
            "-m",
            "uvicorn",
            "vocal_analyzer.web.app:create_app",
            "--factory",
            "--port",
            str(port),
        ],
        cwd=outside,
        env=env,
    )
    try:
        base = f"http://127.0.0.1:{port}"
        check(base)
        with urlopen(f"{base}/api/v1/benchmarks/history", timeout=5) as response:
            assert json.load(response) == {"records": [], "total": 0}
    finally:
        server.terminate()
        server.wait(timeout=10)
