"""Behavior of the browser runtime build's flag check, build record, Pyodide copy and cache."""

from __future__ import annotations

import importlib.util
import io
import json
import os
import shlex
import shutil
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

import annotated_types
import pytest

from scripts.ci_changes import needs_browser_runtime

REQUIRED = ("-fno-fast-math", "-ffp-contract=off", "-ffile-prefix-map=/work=/build")
GOOD = "-O2 -fno-fast-math -ffp-contract=off -ffile-prefix-map=/work=/build"


def load_build():
    # build.py is a script beside the modules it imports.
    if "web/browser-runtime" not in sys.path:
        sys.path.insert(0, "web/browser-runtime")
    spec = importlib.util.spec_from_file_location("runtime_build", "web/browser-runtime/build.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def ninja(*flags: str, link: str = "-O2 -s SIDE_MODULE=1") -> str:
    statements = [
        f"build obj{index}.o: CXX_COMPILER source{index}.cpp\n"
        f"  DEP_FILE = obj{index}.o.d\n"
        f"  FLAGS = {value}\n"
        "  INCLUDES = -I/work/include\n"
        for index, value in enumerate(flags)
    ]
    statements.append(
        f"build parselmouth.so: CXX_SHARED_LIBRARY_LINKER obj0.o\n  LINK_FLAGS = {link}\n"
    )
    return "CONFIGURATION = Release\n\n" + "\n".join(statements)


def test_records_the_generated_compile_and_link_flags() -> None:
    build = load_build()
    text = ninja(GOOD + " -DNDEBUG -std=gnu++17", GOOD + " -DNDEBUG", GOOD + " -DNDEBUG")

    compile_flags, link_flags = build.generated_flags(text, REQUIRED)

    assert compile_flags == [GOOD + " -DNDEBUG", GOOD + " -DNDEBUG -std=gnu++17"]
    assert link_flags == ["-O2 -s SIDE_MODULE=1"]


@pytest.mark.parametrize(
    "flags",
    [
        "-O2 -fno-fast-math -ffile-prefix-map=/work=/build -DNDEBUG",
        # A compile line without -DNDEBUG is still a compile line and must be checked.
        "-O2 -fno-fast-math -ffile-prefix-map=/work=/build",
        "-O2 -fno-fast-math -ffp-contract=off",
    ],
)
def test_rejects_any_compile_line_missing_a_required_flag(flags: str) -> None:
    build = load_build()

    with pytest.raises(ValueError, match="lost required flags"):
        build.generated_flags(ninja(GOOD + " -DNDEBUG", flags), REQUIRED)


def test_rejects_an_inventory_without_compile_lines() -> None:
    build = load_build()

    with pytest.raises(ValueError, match="no FLAGS lines"):
        build.generated_flags("CONFIGURATION = Release\n\nbuild all: phony\n", REQUIRED)


def test_rejects_an_inventory_with_only_link_lines() -> None:
    build = load_build()
    text = "build parselmouth.so: CXX_SHARED_LIBRARY_LINKER a.o\n  LINK_FLAGS = " + GOOD + "\n"

    with pytest.raises(ValueError, match="no FLAGS lines"):
        build.generated_flags(text, REQUIRED)


def installed_xbuildenv(work: Path) -> Path:
    """Lay out work/xbuildenv as pyodide-build does after installing from a local URL."""
    url = (work / "downloads/xbuildenv.tar").as_uri()
    version = url.replace("://", "_").replace(".", "_").replace("/", "_").replace(":", "_")
    installed = work / "xbuildenv" / version
    (installed / "xbuildenv/pyodide-root").mkdir(parents=True)
    (work / "xbuildenv/xbuildenv").symlink_to(installed)
    return installed / "xbuildenv/pyodide-root"


def record_for(work: Path) -> dict:
    """A build record whose flags name the work directory as build() passes it.

    pyodide-build reports the resolved xbuildenv path, and build() maps both the
    given and the resolved work directory to /build.
    """
    root = installed_xbuildenv(work).resolve()
    prefix = shlex.join(
        f"-ffile-prefix-map={path}=/build" for path in sorted({str(work), str(work.resolve())})
    )
    return {
        "compile_flags": [f"-O2 -I{root}/cpython/include {GOOD} {prefix}"],
        "link_flags": [f"-O2 -L{root}/cpython/lib -s SIDE_MODULE=1"],
        "build_environment": {
            "PARSELMOUTH_EXTRA_CMAKE_ARGS": f"'-DCMAKE_C_FLAGS_RELEASE={prefix}'"
        },
    }


def runner_work(root: Path, runner: str) -> Path:
    return root / f"home/runner/actions-runner/{runner}/_work/_temp/wasm-build"


def test_build_record_is_the_same_for_any_work_directory(tmp_path: Path) -> None:
    build = load_build()
    first, second = runner_work(tmp_path, "vocal-1"), runner_work(tmp_path, "vocal-2")

    records = [build.portable_record(record_for(work), work) for work in (first, second)]

    assert records[0] == records[1]
    assert "actions-runner" not in records[0]
    flags = json.loads(records[0])["compile_flags"][0]
    assert "-ffile-prefix-map=/build=/build" in flags
    pyodide = build.LOCK["versions"]["pyodide"]
    assert f"-I/build/xbuildenv/{pyodide}/xbuildenv/pyodide-root/cpython/include" in flags


def test_build_record_omits_a_work_directory_reached_through_a_link(tmp_path: Path) -> None:
    build = load_build()
    (tmp_path / "real").mkdir()
    (tmp_path / "linked").symlink_to(tmp_path / "real", target_is_directory=True)
    work = runner_work(tmp_path / "linked", "vocal-1")

    text = build.portable_record(record_for(work), work)

    assert "actions-runner" not in text
    assert str(tmp_path) not in text
    assert str(tmp_path.resolve()) not in text


PYODIDE_RELEASE = {
    "pyodide.mjs": b"loader",
    "pyodide.asm.js": b"glue",
    "pyodide.asm.wasm": b"wasm",
    "python_stdlib.zip": b"stdlib",
    "pyodide-lock.json": b"{}",
    "pyodide.js": b"classic loader",
    "pyodide.d.ts": b"types",
    "ffi.d.ts": b"types",
    "package.json": b"{}",
    "python": b"#!/bin/sh",
    "python.bat": b"@echo off",
    "python.exe": b"MZ",
    "python_cli_entry.mjs": b"cli",
}


def test_pyodide_copy_keeps_only_the_files_the_browser_loads(tmp_path: Path) -> None:
    build = load_build()
    release = tmp_path / "release"
    release.mkdir()
    for name, data in PYODIDE_RELEASE.items():
        (release / name).write_bytes(data)

    build.copy_pyodide(release, tmp_path / "pyodide")

    loaded = (
        "pyodide.mjs",
        "pyodide.asm.js",
        "pyodide.asm.wasm",
        "python_stdlib.zip",
        "pyodide-lock.json",
    )
    assert tree(tmp_path / "pyodide") == {name: PYODIDE_RELEASE[name] for name in loaded}


def test_pyodide_copy_fails_when_the_release_lacks_a_loaded_file(tmp_path: Path) -> None:
    build = load_build()
    release = tmp_path / "release"
    release.mkdir()
    for name, data in PYODIDE_RELEASE.items():
        if name != "python_stdlib.zip":
            (release / name).write_bytes(data)

    with pytest.raises(ValueError, match=r"python_stdlib\.zip"):
        build.copy_pyodide(release, tmp_path / "pyodide")


def compiled_work(root: Path) -> Path:
    files = {
        "wheel/praat_parselmouth-0.4.7-cp313-cp313-pyodide_2025_0_wasm32.whl": b"wheel",
        "build-record.json": b"{}",
        "emscripten-licenses/LICENSE": b"mit",
        "emscripten-licenses/system/lib/libc/musl/COPYRIGHT": b"musl",
        "source/praat/main.cpp": b"not an output",
    }
    for name, data in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_bytes(data)
    return root


def tree(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def test_restores_only_the_stored_compiled_outputs(tmp_path: Path) -> None:
    build = load_build()
    built = compiled_work(tmp_path / "built")
    build.store_compiled(built, tmp_path / "cache", "key-1")

    fresh = tmp_path / "fresh"
    assert build.restore_compiled(fresh, tmp_path / "cache", "key-1")

    expected = {name: data for name, data in tree(built).items() if not name.startswith("source/")}
    assert tree(fresh) == expected


@pytest.mark.parametrize("stored", [None, "key-0"])
def test_empty_or_other_key_cache_is_not_restored(tmp_path: Path, stored: str | None) -> None:
    build = load_build()
    if stored:
        build.store_compiled(compiled_work(tmp_path / "built"), tmp_path / "cache", stored)

    assert not build.restore_compiled(tmp_path / "fresh", tmp_path / "cache", "key-1")
    assert not (tmp_path / "fresh").exists()


def test_cached_file_that_differs_from_its_recorded_hash_fails(tmp_path: Path) -> None:
    build = load_build()
    build.store_compiled(compiled_work(tmp_path / "built"), tmp_path / "cache", "key-1")
    (tmp_path / "cache/build-record.json").write_text('{"edited": true}')

    with pytest.raises(ValueError, match="SHA-256 mismatch"):
        build.restore_compiled(tmp_path / "fresh", tmp_path / "cache", "key-1")


def test_storing_replaces_an_earlier_cache(tmp_path: Path) -> None:
    build = load_build()
    build.store_compiled(compiled_work(tmp_path / "old"), tmp_path / "cache", "key-0")
    (tmp_path / "cache/emscripten-licenses/stale").write_text("left over")
    build.store_compiled(compiled_work(tmp_path / "new"), tmp_path / "cache", "key-1")

    assert build.restore_compiled(tmp_path / "fresh", tmp_path / "cache", "key-1")
    assert not (tmp_path / "fresh/emscripten-licenses/stale").exists()
    assert not (tmp_path / "cache/emscripten-licenses/stale").exists()


def test_compiled_key_changes_with_each_input(tmp_path: Path, monkeypatch) -> None:
    build = load_build()
    recipe = tmp_path / "recipe"
    shutil.copytree(Path("web/browser-runtime"), recipe)
    monkeypatch.setattr(build, "HERE", recipe)
    work = tmp_path / "work"
    baseline = build.compiled_key(work)

    assert build.compiled_key(work) == baseline
    assert build.compiled_key(tmp_path / "other-work") != baseline
    inputs = [
        "build.py",
        "runtime.lock.json",
        build.LOCK["build"]["requirements"],
        *(patch["path"] for patch in build.LOCK["build"]["patches"]),
    ]
    for name in inputs:
        original = (recipe / name).read_bytes()
        (recipe / name).write_bytes(original + b"\n")
        assert build.compiled_key(work) != baseline, name
        (recipe / name).write_bytes(original)
    monkeypatch.setattr(build.platform, "machine", lambda: "another-arch")
    assert build.compiled_key(work) != baseline


def test_application_bundle_carries_the_entry_and_annotated_types(tmp_path: Path) -> None:
    build = load_build()

    build.application_bundle(tmp_path / "application.zip", Path(annotated_types.__file__).parent)

    with zipfile.ZipFile(tmp_path / "application.zip") as archive:
        names = set(archive.namelist())
    assert {
        "browser_entry.py",
        "annotated_types/__init__.py",
    } <= names
    assert "annotated_types/test_cases.py" not in names


# Phrases from the attribution each dataset license asks for, as DATA-NOTICES.md words them.
PVQD_ATTRIBUTION = (
    "Contains data adapted from the Perceptual Voice Qualities Database (PVQD), "
    "Patrick R. Walden, Mendeley Data V4, doi:10.17632/9dz247gnyb.4"
)
LIBRISPEECH_ATTRIBUTION = (
    "Contains data derived from the LibriSpeech ASR corpus (Panayotov, Chen, Povey "
    "and Khudanpur, openslr.org/12)"
)


def attributions(text: str) -> list[str]:
    words = " ".join(text.split())
    return [phrase for phrase in (PVQD_ATTRIBUTION, LIBRISPEECH_ATTRIBUTION) if phrase in words]


def test_application_bundle_carries_the_data_notice_beside_the_derived_artifacts(
    tmp_path: Path,
) -> None:
    build = load_build()

    build.application_bundle(tmp_path / "application.zip", Path(annotated_types.__file__).parent)

    with zipfile.ZipFile(tmp_path / "application.zip") as archive:
        names = set(archive.namelist())
        notice = archive.read("DATA-NOTICES.md").decode()
    assert {
        "vocal_analyzer/perception/artifacts/pvqd_voice_quality_v4.json",
        "vocal_analyzer/engine/artifacts/resonance_scale_templates_v1.json",
    } <= names
    assert attributions(notice) == [PVQD_ATTRIBUTION, LIBRISPEECH_ATTRIBUTION]


def test_corresponding_source_archive_carries_the_data_notice(tmp_path: Path) -> None:
    build = load_build()
    build.archive_sources(build.application_sources(), tmp_path / "source.tar.gz", build.EPOCH)

    with tarfile.open(tmp_path / "source.tar.gz") as archive:
        notice = archive.extractfile("application/DATA-NOTICES.md").read().decode()
        names = set(archive.getnames())
    assert "application/src/vocal_analyzer/perception/artifacts/pvqd_voice_quality_v4.json" in names
    assert attributions(notice) == [PVQD_ATTRIBUTION, LIBRISPEECH_ATTRIBUTION]


def test_every_bundled_source_file_selects_the_runtime_check(tmp_path: Path) -> None:
    build = load_build()

    build.application_bundle(tmp_path / "application.zip", Path(annotated_types.__file__).parent)

    with zipfile.ZipFile(tmp_path / "application.zip") as archive:
        sources = [
            f"src/{name}" for name in archive.namelist() if name.startswith("vocal_analyzer/")
        ]
    assert "src/vocal_analyzer/exercises/library.py" in sources
    assert [path for path in sources if not needs_browser_runtime([path])] == []


# The native oracle steps' PYTHONPATH; their scripts run from spikes/praat_browser,
# which puts that directory on sys.path too.
ORACLE_PYTHONPATH = "src:.:web/browser-runtime:spikes/praat_browser"
LOADED_REPO_FILES = """
import json, sys
from pathlib import Path
import compare, fixtures, report, suite
root = Path.cwd().resolve()
files = set()
for module in list(sys.modules.values()):
    location = Path(getattr(module, "__file__", None) or "/").resolve()
    if location.is_relative_to(root) and "site-packages" not in location.parts:
        files.add(location.relative_to(root).as_posix())
print(json.dumps(sorted(files)))
"""


def test_every_repo_file_the_native_oracle_imports_selects_the_runtime_check() -> None:
    sources = json.loads(
        subprocess.run(
            [sys.executable, "-c", LOADED_REPO_FILES],
            env={**os.environ, "PYTHONPATH": ORACLE_PYTHONPATH},
            check=True,
            capture_output=True,
            text=True,
        ).stdout
    )

    assert {
        "spikes/praat_browser/compare.py",
        "src/vocal_analyzer/benchmark_reader/__init__.py",
        "tests/__init__.py",
        "tests/helpers/__init__.py",
        "tests/helpers/streaming_audio.py",
    } <= set(sources)
    assert [path for path in sources if not needs_browser_runtime([path])] == []


def test_vendored_package_comes_from_the_pinned_sdist(tmp_path: Path) -> None:
    build = load_build()
    downloads = tmp_path / "downloads"
    downloads.mkdir()
    with tarfile.open(downloads / "annotated_types_source.tar", "w:gz") as archive:
        for name, body in (
            ("annotated_types-0.7.0/annotated_types/__init__.py", b"X = 1\n"),
            ("annotated_types-0.7.0/LICENSE", b"MIT\n"),
        ):
            info = tarfile.TarInfo(name)
            info.size = len(body)
            archive.addfile(info, io.BytesIO(body))
    (tmp_path / "annotated_types_source" / "stale").mkdir(parents=True)

    package = build.vendored_package(tmp_path, "annotated_types_source") / "annotated_types"

    assert (package / "__init__.py").read_text() == "X = 1\n"
    assert not (tmp_path / "annotated_types_source" / "stale").exists()
