"""Packaging regression tests."""

from __future__ import annotations

import subprocess
from pathlib import Path
from zipfile import ZipFile

import vocal_analyzer

REPO_ROOT = Path(__file__).resolve().parents[1]
AUDIO_SUFFIXES = {".aif", ".aiff", ".flac", ".m4a", ".mp3", ".ogg", ".wav"}


def test_package_docstring_uses_descriptive_language() -> None:
    doc = vocal_analyzer.__doc__ or ""
    assert "feminization" not in doc
    assert "gender perception" not in doc


def test_wheel_installs_benchmarks_without_local_payloads(tmp_path: Path) -> None:
    """The built wheel ships benchmark code and public baselines while excluding
    caches, artifacts, private-local data, perf fixtures, audio payloads, and
    benchmark markdown filler."""
    dist_dir = tmp_path / "dist"
    result = subprocess.run(
        ["uv", "build", "--wheel", "--out-dir", str(dist_dir)],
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
        n for n in names
        if n.startswith("benchmarks/") and Path(n).suffix.lower() in AUDIO_SUFFIXES
    ]
    assert not audio_offenders, f"audio payloads leaked into wheel: {audio_offenders}"

    md_offenders = [n for n in names if n.startswith("benchmarks/") and n.endswith(".md")]
    assert not md_offenders, f"benchmark markdown leaked into wheel: {md_offenders}"

    git_offenders = [n for n in names if n.endswith(("/.gitignore", "/.gitkeep"))]
    assert not git_offenders, f"git placeholder files leaked into wheel: {git_offenders}"
