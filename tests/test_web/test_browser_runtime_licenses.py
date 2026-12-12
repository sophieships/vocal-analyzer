"""Source preparation, corresponding source and licenses for the browser runtime."""

import hashlib
import importlib.util
import io
import json
import shutil
import sys
import tarfile
import zipfile
from pathlib import Path

import pytest

BUILD = Path(__file__).resolve().parents[2] / "web/browser-runtime/build.py"
sys.path.insert(0, str(BUILD.parent))  # build.py is a script beside the modules it imports
spec = importlib.util.spec_from_file_location("browser_runtime_build", BUILD)
build = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build)


def write_archive(path: Path, root: str, files: dict[str, str | bytes]) -> Path:
    with tarfile.open(path, "w:gz") as archive:
        for name, content in files.items():
            data = content.encode() if isinstance(content, str) else content
            info = tarfile.TarInfo(f"{root}/{name}")
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
    return path


def write_tree(root: Path, files: dict[str, str]) -> Path:
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text)
    return root


def collected(destination: Path) -> set[str]:
    return {p.relative_to(destination).as_posix() for p in destination.rglob("*") if p.is_file()}


def committed_licenses() -> set[str]:
    root = BUILD.parent / "licenses"
    return {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}


def test_collector_finds_license_files_with_nonstandard_names(tmp_path: Path) -> None:
    archive = write_archive(
        tmp_path / "parselmouth.tar",
        "praat_parselmouth-0.4.7",
        {
            "LICENSE": "gpl3",
            "praat/main/GNU_General_Public_License.txt": "gpl2",
            "praat/external/opusfile/OPUS_LICENCE": "opus",
            "praat/external/vorbis/COPYING": "vorbis",
            "src/highway/LICENSE-BSD3": "bsd",
            "Doc/license.rst": "cpython bundled",
            "praat/main/main_Praat.cpp": "code",
            "Python/getcopyright.c": "code",
            "Doc/mac_installer_license.png": "image",
        },
    )
    emscripten = write_tree(
        tmp_path / "sdk/emsdk-1/upstream/emscripten",
        {
            "LICENSE": "mit-ncsa",
            "system/lib/libc/musl/COPYRIGHT": "musl",
            "system/lib/libcxx/LICENSE.TXT": "llvm",
            "system/lib/libcxx/src/string.cpp": "code",
            "third_party/unused/LICENSE": "not linked",
        },
    )

    build.collect_licenses([archive], emscripten, tmp_path / "LICENSES")

    assert (
        collected(tmp_path / "LICENSES")
        == {
            "parselmouth/LICENSE",
            "parselmouth/praat/main/GNU_General_Public_License.txt",
            "parselmouth/praat/external/opusfile/OPUS_LICENCE",
            "parselmouth/praat/external/vorbis/COPYING",
            "parselmouth/src/highway/LICENSE-BSD3",
            "parselmouth/Doc/license.rst",
            "emscripten/LICENSE",
            "emscripten/system/lib/libc/musl/COPYRIGHT",
            "emscripten/system/lib/libcxx/LICENSE.TXT",
        }
        | committed_licenses()
    )
    assert (
        tmp_path / "LICENSES/parselmouth/praat/external/opusfile/OPUS_LICENCE"
    ).read_text() == "opus"


def assembled_distribution(output: Path) -> Path:
    """A distribution holding every license file the lock requires and the real NOTICES.md."""
    for paths in build.LOCK["notices"].values():
        write_tree(output / "LICENSES", {path: "license" for path in paths})
    shutil.copyfile(BUILD.parent / "NOTICES.md", output / "NOTICES.md")
    return output


def test_notices_cover_every_shipped_component(tmp_path: Path) -> None:
    build.verify_notices(assembled_distribution(tmp_path))


def test_missing_license_file_fails_the_build(tmp_path: Path) -> None:
    output = assembled_distribution(tmp_path)
    (output / "LICENSES/parselmouth/praat/main/GNU_General_Public_License.txt").unlink()

    with pytest.raises(ValueError, match="License file missing for praat"):
        build.verify_notices(output)


def test_notices_must_reference_each_license_file(tmp_path: Path) -> None:
    output = assembled_distribution(tmp_path)
    notices = output / "NOTICES.md"
    notices.write_text(notices.read_text().replace("LICENSES/emscripten/LICENSE", "Emscripten"))

    with pytest.raises(ValueError, match="does not reference LICENSES/emscripten/LICENSE"):
        build.verify_notices(output)


def test_shipped_component_without_notices_fails_the_build(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    output = assembled_distribution(tmp_path)
    monkeypatch.setitem(build.LOCK, "versions", build.LOCK["versions"] | {"libsndfile": "1.2"})

    with pytest.raises(ValueError, match="Components without license notices: libsndfile"):
        build.verify_notices(output)


def test_committed_license_files_listed_in_the_lock_exist() -> None:
    committed = committed_licenses()
    directories = {path.split("/")[0] for path in committed}
    listed = {
        path
        for paths in build.LOCK["notices"].values()
        for path in paths
        if path.split("/")[0] in directories
    }
    assert listed
    assert listed <= committed


@pytest.fixture
def praat_downloads(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    downloads = tmp_path / "downloads"
    downloads.mkdir()
    # Both patches run against excerpts of the upstream files.
    archives = {
        "parselmouth": {
            "praat/CMakeLists.txt": "\n" * 53
            + (
                "\n# Trying to convert the flags from the Praat makefiles...\n"
                "if (UNIX)\n"
                "\tset(PRAAT_FLAGS ${PRAAT_FLAGS} -pthread)\n"
                "\tset(PRAAT_FLAGS_PRIVATE ${PRAAT_FLAGS_PRIVATE} -Wno-trigraphs)\n"
                '\tif (CMAKE_CXX_COMPILER_ID MATCHES "Clang")\n'
                "\t\tset(PRAAT_FLAGS_PRIVATE ${PRAAT_FLAGS_PRIVATE} "
                "-Wno-logical-op-parentheses -Wno-shift-op-parentheses) "
                "# Clang complains a lot about '-Wlogical-op-parentheses' and "
                "'-Wshift-op-parentheses' warnings, but GCC doesn't know this option\n"
            ),
            "praat/melder/melder_real.h": "\n" * 20
            + (
                "/*\n\tThe following is checked in praat.h.\n*/\n"
                'using longdouble = long double;   // typically 80 bits ("extended") '
                "precision, but stored in 96 or 128 bits; on some platforms only 64 bits\n"
                "\n//static const double undefined = (0.0/0.0);   // NaN\n"
                "static const double undefined = NAN;\n"
            ),
            "pybind11/LICENSE": "original\n",
        },
        "pybind11": {"LICENSE": "replacement\n"},
    }
    sources = {"numpy": build.LOCK["sources"]["numpy"]}
    for name, files in archives.items():
        archive = write_archive(downloads / f"{name}.tar", name, files)
        sources[name] = {
            "url": archive.with_suffix(".missing").as_uri(),
            "sha256": hashlib.sha256(archive.read_bytes()).hexdigest(),
        }
    monkeypatch.setitem(build.LOCK, "sources", sources)
    return downloads


@pytest.mark.usefixtures("praat_downloads")
def test_prepare_applies_the_praat_precision_patch(tmp_path: Path) -> None:
    source = build.prepare(tmp_path)

    assert "using longdouble = double;" in (source / "praat/melder/melder_real.h").read_text()


def test_prepare_rejects_unpinned_parselmouth_source(tmp_path: Path, praat_downloads: Path) -> None:
    archive = praat_downloads / "parselmouth.tar"
    archive.write_bytes(archive.read_bytes() + b"different release")

    with pytest.raises(ValueError, match=r"SHA-256 mismatch: .*parselmouth\.tar"):
        build.prepare(tmp_path)


def test_corresponding_source_replays_the_praat_precision_patch(
    tmp_path: Path, praat_downloads: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    zip_buffer = io.BytesIO()
    with zipfile.ZipFile(zip_buffer, "w"):
        pass
    empty_zip = zip_buffer.getvalue()
    pyodide_files: dict[str, str | bytes] = dict.fromkeys(build.PYODIDE_FILES, "")
    pyodide_files["python_stdlib.zip"] = empty_zip
    pyodide_files["pyodide-lock.json"] = json.dumps(
        {"packages": {"numpy": build.LOCK["sources"]["numpy"]}}
    )
    write_archive(praat_downloads / "pyodide_core.tar", "pyodide", pyodide_files)
    write_archive(
        praat_downloads / "annotated_types_source.tar", "sdist", {"annotated_types/__init__.py": ""}
    )
    wheel = tmp_path / f"test-{build.LOCK['abi']}.whl"
    with zipfile.ZipFile(wheel, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("parselmouth.so", "test wheel")
    (tmp_path / "build-record.json").write_text(
        json.dumps({"wheel_sha256": hashlib.sha256(wheel.read_bytes()).hexdigest()})
    )
    monkeypatch.setattr(build, "fetch", lambda spec, path: path.write_bytes(empty_zip))
    monkeypatch.setattr(build, "collect_licenses", lambda *args: None)
    monkeypatch.setattr(build, "verify_notices", lambda _: None)

    distribution = tmp_path / "distribution"
    build.package(tmp_path, wheel, distribution)

    replay = tmp_path / "replay"
    with tarfile.open(distribution / "corresponding-source.tar.gz") as archive:
        archive.extractall(replay, filter="data")
    (replay / "upstream").rename(replay / "downloads")
    monkeypatch.setattr(build, "HERE", replay / "recipe")
    lock = json.loads((replay / "recipe/runtime.lock.json").read_text())
    lock["sources"] = build.LOCK["sources"]
    monkeypatch.setattr(build, "LOCK", lock)

    source = build.prepare(replay)

    assert "using longdouble = double;" in (source / "praat/melder/melder_real.h").read_text()
