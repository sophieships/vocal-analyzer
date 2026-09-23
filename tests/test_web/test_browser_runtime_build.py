"""Behaviour of the browser runtime build's generated compiler-flag check."""

from __future__ import annotations

import importlib.util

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
