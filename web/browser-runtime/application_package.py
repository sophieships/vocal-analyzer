"""The application's files in the runtime distribution: the bundle the browser unpacks
and the application part of the corresponding-source archive."""

import gzip
import tarfile
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DATA_NOTICES = ROOT / "DATA-NOTICES.md"


def archive_sources(paths, destination, epoch):
    with (
        destination.open("wb") as output,
        gzip.GzipFile(filename="", mode="wb", fileobj=output, mtime=epoch) as compressed,
        tarfile.open(fileobj=compressed, mode="w") as archive,
    ):
        for path, name in sorted(paths, key=lambda pair: pair[1]):
            info = archive.gettarinfo(str(path), name)
            info.mtime = epoch
            info.uid = info.gid = 0
            info.uname = info.gname = ""
            info.mode = 0o644
            with path.open("rb") as file:
                archive.addfile(info, file)


def application_sources():
    """The application's entries in the corresponding-source archive, with the notice
    for the dataset-derived JSON files among them."""
    entries = [
        (p, "application/" + p.relative_to(ROOT).as_posix())
        for p in (ROOT / "src/vocal_analyzer").rglob("*")
        if p.is_file() and p.suffix in {".py", ".json"}
    ]
    entries.append((HERE / "wasm_batch.py", "application/web/browser-runtime/wasm_batch.py"))
    entries.append((ROOT / "pyproject.toml", "application/pyproject.toml"))
    entries.append((DATA_NOTICES, "application/DATA-NOTICES.md"))
    return entries


def application_bundle(destination, annotated_types):
    # Shared scientific report import closure. Optional model weights live elsewhere.
    # ``annotated_types`` is that package's directory; the exercise contracts carry
    # their bounds as its metadata.
    package = ROOT / "src/vocal_analyzer"
    paths = [package / "__init__.py", package / "pipeline.py"]
    for name in (
        "engine",
        "models",
        "summaries",
        "perception",
        "visualizations",
        "exercises",
        "realtime",
    ):
        paths.extend((package / name).rglob("*.py"))
        paths.extend((package / name).rglob("*.json"))
    native_adapters = {
        "native_inference.py",
        "_whisper_faster.py",
        "_whisper_mlx.py",
        "transcription.py",
    }
    paths = [
        path
        for path in paths
        if not (path.parent == package / "engine" and path.name in native_adapters)
    ]
    import platformdirs

    external = Path(platformdirs.__file__).parent
    entries = [
        (path, path.relative_to(package.parent).as_posix()) for path in paths if path.is_file()
    ]
    entries.extend(
        (path, path.relative_to(external.parent).as_posix()) for path in external.rglob("*.py")
    )
    entries.extend(
        (path, f"annotated_types/{path.name}")
        for path in annotated_types.glob("*.py")
        if path.name != "test_cases.py"
    )
    entries.extend((HERE / name, name) for name in ("browser_entry.py", "wasm_batch.py"))
    # The bundle carries JSON artifacts derived from PVQD and LibriSpeech; their
    # licenses ask for the attribution to travel with them.
    entries.append((DATA_NOTICES, "DATA-NOTICES.md"))
    with zipfile.ZipFile(destination, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path, name in sorted(entries, key=lambda pair: pair[1]):
            info = zipfile.ZipInfo(name, (2025, 5, 29, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, path.read_bytes())
