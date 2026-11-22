"""Packaging regression tests."""

from __future__ import annotations

import subprocess
from pathlib import Path
from zipfile import ZipFile

REPO_ROOT = Path(__file__).resolve().parents[1]
AUDIO_SUFFIXES = {".aif", ".aiff", ".flac", ".m4a", ".mp3", ".ogg", ".wav"}


def test_wheel_installs_benchmarks_without_local_payloads(tmp_path: Path) -> None:
    """The built wheel ships benchmark code and public baselines while excluding
    caches, artifacts, private-local data, perf fixtures, audio payloads, and
    benchmark markdown filler."""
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

    assert "benchmarks/__init__.py" in names
    assert "benchmarks/run.py" in names
    assert "benchmarks/perf/run.py" in names
    # Modules imported by src/vocal_analyzer/web/benchmark_api.py must ship
    # so the dashboard resolves them from the installed package.
    for required in (
        "benchmarks/history.py",
        "benchmarks/paths.py",
        "benchmarks/tolerances.py",
        "benchmarks/perf/history.py",
        "benchmarks/perf/paths.py",
    ):
        assert required in names, f"missing wheel member required by benchmark_api: {required}"
    assert any(
        name.startswith("benchmarks/baselines/public/") and name.endswith("/results.json")
        for name in names
    )

    excluded_prefixes = (
        "benchmarks/.artifacts/",
        "benchmarks/.cache/",
        "benchmarks/private_local/",
        "benchmarks/perf/fixtures/",
    )
    prefix_offenders = [n for n in names if n.startswith(excluded_prefixes)]
    assert not prefix_offenders, f"excluded-prefix paths leaked into wheel: {prefix_offenders}"

    audio_offenders = [
        n for n in names if n.startswith("benchmarks/") and Path(n).suffix.lower() in AUDIO_SUFFIXES
    ]
    assert not audio_offenders, f"audio payloads leaked into wheel: {audio_offenders}"

    md_offenders = [n for n in names if n.startswith("benchmarks/") and n.endswith(".md")]
    assert not md_offenders, f"benchmark markdown leaked into wheel: {md_offenders}"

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
    import socket

    from scripts.check_packaged_docs import check

    outside = tmp_path / "outside"
    outside.mkdir()
    bin_dir, env = _installed(outside, f"{wheel}[web]", str(core_wheel))
    python = bin_dir / "python"
    subprocess.run(
        [
            str(python),
            "-c",
            "from benchmarks import paths; "
            "assert not paths.IS_CHECKOUT; "
            "assert 'site-packages' not in str(paths.ARTIFACTS_DIR); "
            "paths.ensure_layout()",
        ],
        check=True,
        cwd=outside,
        env=env,
    )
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
        check(f"http://127.0.0.1:{port}")
    finally:
        server.terminate()
        server.wait(timeout=10)
