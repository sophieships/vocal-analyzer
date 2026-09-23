"""Behaviour of the browser runtime build's compiler-flag check and compiled-runtime cache."""

from __future__ import annotations

import importlib.util
import shutil
from pathlib import Path

import pytest

REQUIRED = ("-fno-fast-math", "-ffp-contract=off", "-ffile-prefix-map=/work=/build")
GOOD = "-O2 -fno-fast-math -ffp-contract=off -ffile-prefix-map=/work=/build"


def load_build():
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
