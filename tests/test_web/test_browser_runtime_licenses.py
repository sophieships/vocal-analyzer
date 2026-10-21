"""License collection and notice coverage for the browser acoustic runtime build."""

import importlib.util
import io
import shutil
import sys
import tarfile
from pathlib import Path

import pytest

BUILD = Path(__file__).resolve().parents[2] / "web/browser-runtime/build.py"
sys.path.insert(0, str(BUILD.parent))  # build.py is a script beside the modules it imports
spec = importlib.util.spec_from_file_location("browser_runtime_build", BUILD)
build = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build)


def write_archive(path: Path, root: str, files: dict[str, str]) -> Path:
    with tarfile.open(path, "w:gz") as archive:
        for name, text in files.items():
            data = text.encode()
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
